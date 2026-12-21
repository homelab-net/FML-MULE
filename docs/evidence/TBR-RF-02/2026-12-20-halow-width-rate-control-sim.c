// SPDX-License-Identifier: GPL-2.0-or-later
// Links unmodified mmrc.c (GPL-2.0-or-later) from Morse Micro's driver.
/*
 * Drive Morse Micro's rate control (mmrc.c, driver release 1.17.9, unmodified)
 * with a modelled link, to see which width and MCS it settles on for one peer.
 *
 * The model, all of it an estimate:
 *   - SNR at width b = SNR at 1 MHz - 10*log10(b)  (noise grows with width).
 *   - Packet error rate per MCS: a logistic curve around a 50% point (thr_db),
 *     about 2 dB from 90% to 10% error.
 *   - Slow fading: SNR moves by a Gaussian with sigma `fade` dB every 50 ms.
 *   - Airtime per attempt: payload / PHY rate + fixed overhead (preamble,
 *     ack, backoff): 900 us at 1 MHz, 500 us wider.
 * The rate control sees only what the driver gives it: the chain it asked
 * for, and the total number of attempts (rc.c: morse_rc_sta_set_rates).
 *
 * Usage: sim <op_bw_mhz 1|2|4|8> <snr_1mhz_db> <fade_db> <mcs10_mode 0|2|3> <seed>
 *   mcs10_mode as the driver's module option: 0 off (its default), 2 auto, 3 forced.
 * Prints: op_bw snr goodput_kbps top_rate share
 */
#include "mmrc.h"
#include <math.h>

void sim_assert_hit(int line);

static u64 rng_state;
static double urand(void)
{
	rng_state ^= rng_state << 13; rng_state ^= rng_state >> 7; rng_state ^= rng_state << 17;
	return (rng_state >> 11) * (1.0 / 9007199254740992.0);
}
static double nrand(void)
{
	double u1 = urand() + 1e-12, u2 = urand();
	return sqrt(-2 * log(u1)) * cos(2 * M_PI * u2);
}
void osal_mmrc_seed_random(void) {}
u32 osal_mmrc_random_u32(u32 max) { return (u32)(urand() * (max + 1)) % (max + 1); }

/* 1 spatial stream, long guard, Mb/s (802.11ah tables). Index 10 = MCS10. */
static const double phy_mbps[4][11] = {
	{0.3, 0.6, 0.9, 1.2, 1.8, 2.4, 2.7, 3.0, 0, 0, 0.15},
	{0.65, 1.3, 1.95, 2.6, 3.9, 5.2, 5.85, 6.5, 0, 0, 0},
	{1.35, 2.7, 4.05, 5.4, 8.1, 10.8, 12.15, 13.5, 0, 0, 0},
	{2.925, 5.85, 8.775, 11.7, 17.55, 23.4, 26.325, 29.25, 0, 0, 0},
};
/* SNR (dB) for 50% packet error, ~1000 byte frames; MCS10 is MCS0 sent twice. */
static const double thr_db[11] = {2, 5, 7.5, 10.5, 14, 18, 19.5, 21, 99, 99, -1};

static double snr_at(double snr1, int bw_idx) { return snr1 - 10 * log10((double)(1 << bw_idx)); }
static double per(int mcs, int bw_idx, double snr1)
{
	double s = snr_at(snr1, bw_idx);
	return 1.0 / (1.0 + exp((s - thr_db[mcs]) * 2.0));
}

int main(int argc, char **argv)
{
	if (argc < 6) return 2;
	int op = atoi(argv[1]);
	double snr1 = atof(argv[2]), fade = atof(argv[3]);
	int mcs10 = atoi(argv[4]);
	rng_state = 88172645463325252ULL ^ (u64)atoll(argv[5]) * 2654435761ULL;

	struct mmrc_sta_capabilities caps;
	memset(&caps, 0, sizeof(caps));
	for (int b = op; b > 0; b >>= 1) /* as rc.c morse_rc_sta_add: op width down to 1 MHz */
		caps.bandwidth |= MMRC_MASK(b == 1 ? MMRC_BW_1MHZ : b == 2 ? MMRC_BW_2MHZ :
					    b == 4 ? MMRC_BW_4MHZ : MMRC_BW_8MHZ);
	caps.rates = 0xFF | MMRC_MASK(MMRC_MCS10); /* as rc.c: VHT MCS 0-7 map adds MCS10 */
	caps.guard = MMRC_MASK(MMRC_GUARD_LONG);
	caps.spatial_streams = MMRC_MASK(MMRC_SPATIAL_STREAM_1);
	caps.max_rates = 4;
	caps.max_retries = 2;

	struct mmrc_table *tb = calloc(1, mmrc_memory_required_for_caps(&caps) + sizeof(*tb));
	int rssi = (int)(-108 + snr1);
	mmrc_sta_init(tb, &caps, (s8)(rssi < -127 ? -127 : rssi));

	const double payload_bits = 1000 * 8;
	double t = 0, next_update = 100e3, next_fade = 50e3, fade_now = 0;
	const double end = 60e6, measure_from = 30e6;
	double delivered = 0;
	long first_rate_count[4][11] = {{0}};
	long sent = 0;

	while (t < end) {
		if (t >= next_fade) { fade_now = fade * nrand(); next_fade += 50e3; }
		while (t >= next_update) { mmrc_update(tb); next_update += 100e3; }
		struct mmrc_rate_table chain;
		memset(&chain, 0, sizeof(chain));
		mmrc_get_rates(tb, &chain, 1000);
		/* The driver's mcs10_mode (mac.c morse_mac_apply_mcs10): 2 = AUTO, 3 = FORCED. */
		if (mcs10 == 3) {
			for (int i = 0; i < MMRC_MAX_CHAIN_LENGTH; i++)
				if (chain.rates[i].attempts && chain.rates[i].bw == MMRC_BW_1MHZ &&
				    chain.rates[i].rate == MMRC_MCS0)
					chain.rates[i].rate = MMRC_MCS10;
		} else if (mcs10 == 2) {
			int first = -1, last = -1, n;
			for (n = 0; n < MMRC_MAX_CHAIN_LENGTH; n++) {
				if (chain.rates[n].bw == MMRC_BW_1MHZ) {
					last = n;
					if (first == -1) first = n;
				}
				if (chain.rates[n].attempts == 0) break;
			}
			if (first >= 0 && last > first) {
				for (int j = first + 1; j < n; j++)
					if (chain.rates[j].rate == MMRC_MCS0 && chain.rates[j].bw == MMRC_BW_1MHZ)
						chain.rates[j].rate = MMRC_MCS10;
			} else if (first >= 0 && last == first && n < MMRC_MAX_CHAIN_LENGTH) {
				int pre = chain.rates[last].attempts < 1 ? chain.rates[last].attempts : 1;
				int extra = chain.rates[last].attempts - pre;
				if (extra > 0) {
					chain.rates[n] = chain.rates[last];
					chain.rates[n].rate = MMRC_MCS10;
					chain.rates[last].attempts = pre;
					chain.rates[n].attempts = extra;
				}
			}
		}
		int attempts = 0, ok = 0;
		for (int i = 0; i < MMRC_MAX_CHAIN_LENGTH && !ok; i++) {
			struct mmrc_rate r = chain.rates[i];
			if (r.attempts == 0 || r.rate >= MMRC_MCS_UNUSED) continue;
			double rate = phy_mbps[r.bw][r.rate];
			if (rate <= 0) rate = 0.1;
			for (int a = 0; a < r.attempts && !ok; a++) {
				attempts++;
				t += payload_bits / rate + (r.bw == MMRC_BW_1MHZ ? 900 : 500);
				if (urand() >= per(r.rate, r.bw, snr1 + fade_now)) ok = 1;
			}
		}
		if (t >= measure_from) {
			struct mmrc_rate f = chain.rates[0];
			if (f.bw < 4 && f.rate < 11) first_rate_count[f.bw][f.rate]++;
			sent++;
			if (ok) delivered += payload_bits;
		}
		if (attempts) mmrc_feedback(tb, &chain, attempts, false);
	}
	int bb = 0, bm = 0;
	for (int b = 0; b < 4; b++)
		for (int m = 0; m < 11; m++)
			if (first_rate_count[b][m] > first_rate_count[bb][bm]) { bb = b; bm = m; }
	printf("%d %.1f %.0f %dMHz-MCS%d %.2f\n", op, snr1,
	       delivered / (end - measure_from) * 1e3, 1 << bb, bm,
	       sent ? (double)first_rate_count[bb][bm] / sent : 0.0);
	return 0;
}
/* The library's own assert (mmrc.c rate_update_index). Its sampling draws a
 * row index up to and including the row count (osal_mmrc_random_u32 is
 * inclusive), and the row one past the end trips the assert, which then uses
 * row 0. The kernel build would WARN_ON_ONCE. Counted, not fatal. */
static long asserts;
void sim_assert_hit(int line) { (void)line; asserts++; }
