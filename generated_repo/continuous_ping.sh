#!/usr/bin/env bash
# Continuous ICMP ping from the UE namespace (ue1)
# Usage: ./continuous_ping.sh [target_ip] [count]
TARGET=${1:-10.45.0.1}
COUNT=${2:-0}  # 0 = infinite
if [ "$COUNT" -eq 0 ]; then
    sudo ip netns exec ue1 ping -I tun_srsue -D $TARGET > /tmp/ue_continuous_ping.log 2>&1 &
else
    sudo ip netns exec ue1 ping -I tun_srsue -D $TARGET -c $COUNT > /tmp/ue_continuous_ping.log 2>&1 &
fi
