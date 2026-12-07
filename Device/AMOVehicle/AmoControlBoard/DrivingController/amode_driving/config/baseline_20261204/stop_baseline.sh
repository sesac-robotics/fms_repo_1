#!/bin/bash
# 로봇이 멈춘 상태(목표 도착 또는 취소)에서 실행. lane_keeper와 bringup은 마지막에 끈다.
S=amode
for w in P5 P3 P6 P9 P2 P7 P1; do tmux send-keys -t $S:$w C-c 2> /dev/null; sleep 3; done
sleep 3; tmux kill-session -t $S 2> /dev/null
~/baseline_20261204/preflight.sh || ~/baseline_20261204/preflight.sh --kill
