cd ~/fml-gw
GW_ID=fml-bench-gwb ./gw-ctl.sh stop
for p in $(pgrep -f "python3 /tmp/fmlwt/test/bench/tak-tls-eud.py"); do kill "$p"; done
pgrep -fa "fml-lora-gw|tak-tls-eud|lora-eud" | grep -v pgrep | wc -l
