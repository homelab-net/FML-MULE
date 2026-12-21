/* SPDX-License-Identifier: GPL-2.0-or-later */
/* User-space stand-in for the driver's kernel OS layer, for simulation only. */
#ifndef MMRC_OSAL_H__
#define MMRC_OSAL_H__
#include <stdint.h>
#include <stdbool.h>
#include <stddef.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
typedef uint8_t u8; typedef uint16_t u16; typedef uint32_t u32; typedef uint64_t u64;
typedef int8_t s8; typedef int16_t s16; typedef int32_t s32; typedef int64_t s64;
#define BIT_COUNT(_x) (__builtin_popcountl((unsigned long)(_x)))
void sim_assert_hit(int line);
#define MMRC_OSAL_ASSERT(_x) do { if (!(_x)) sim_assert_hit(__LINE__); } while (0)
#define MMRC_OSAL_PR_ERR(...) fprintf(stderr, __VA_ARGS__)
#define BIT(n) (1UL << (n))
#define min(a,b) ((a)<(b)?(a):(b))
#define max(a,b) ((a)>(b)?(a):(b))
#define fallthrough __attribute__((fallthrough))
void osal_mmrc_seed_random(void);
u32 osal_mmrc_random_u32(u32 max);
#endif
