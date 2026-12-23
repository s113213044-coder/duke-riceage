#!/bin/bash
# 在 VM 上執行：放入兩把公鑰、安裝 NFS 伺服器、只分享給 VM 自己（Pi 經 SSH 通道進來）。可重複執行。
set -e
mkdir -p ~/.ssh; chmod 700 ~/.ssh; touch ~/.ssh/authorized_keys; chmod 600 ~/.ssh/authorized_keys
add() { grep -qF "$1" ~/.ssh/authorized_keys || echo "$1" >> ~/.ssh/authorized_keys; }
add 'ssh-ed25519 AAAAC3NzaC1lZDI1NTE5AAAAIJgj3KeKq2FdDKxTEo4PjOQiLONGO+nLp4GnG8xb0a3P laptop'
# Pi 的金鑰只能轉送到 NFS，不能登入執行指令
add 'command="/usr/sbin/nologin",restrict,port-forwarding,permitopen="127.0.0.1:2049" ssh-ed25519 AAAAC3NzaC1lZDI1NTE5AAAAIFlUoPJhWIpNRMF1ggGzIW84zO9hwAh1igF7WFXpARuy fridge-pi-nfs-tunnel'
echo '== SSH keys OK. sudo password next =='
sudo apt-get -o DPkg::Lock::Timeout=120 update -q
sudo DEBIAN_FRONTEND=noninteractive apt-get -o DPkg::Lock::Timeout=120 install -y -q nfs-kernel-server
sudo install -d -o "$(id -u)" -g "$(id -g)" -m 700 /srv/fridge-backup
sudo mkdir -p /etc/exports.d
echo "/srv/fridge-backup 127.0.0.1(rw,sync,no_subtree_check,insecure,all_squash,anonuid=$(id -u),anongid=$(id -g))" | sudo tee /etc/exports.d/fridge.exports
sudo systemctl enable --now ssh nfs-kernel-server
sudo exportfs -ra
sudo exportfs -v
echo '== ALL DONE =='
