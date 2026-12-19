#!/usr/bin/env bash
# Somnia 云服务器的只读巡检：测试文档 003 的只读用例（Y-1、Y-5、Y-8、Y-9、Y-13、Y-15、Y-22～Y-30）。
# 由同目录的 server_inspect.py 经本机 tmp_deploy_scripts/remote.sh 把本文件从 stdin 传到服务器执行，
# 不上传文件、不留残留。远端以 `bash -s` 读入，所以脚本里的命令都不能读 stdin：要输入的用 here-string，
# 或者重定向 /dev/null。
#
# 只用 003 §4.3 白名单里的只读命令；需要 root 的一项都写成 sudo -n，sudo -n 不可用时该项记 SKIP。
# grep / sed / awk / cut / tr / wc / sort 只对已捕获的输出做文本过滤，不碰任何文件。
#
# 输出协议（stdout 只有下面这几种行，供 server_inspect.py 汇总）：
#   RESULT<TAB>用例<TAB>PASS|WARN|FAIL|SKIP<TAB>说明
#   INFO<TAB>用例<TAB>说明
#   BEGIN_UNIT <单元> … END_UNIT <单元>    systemctl cat 的原文，供本机与快照比对
# 第一个参数是 --dry-run 时才做 Y-6 续期演练（约 2 分钟，走 Let's Encrypt staging）。

set -u
export LC_ALL=C SYSTEMD_PAGER='' PAGER=cat

IP=123.207.16.185
APP=/opt/somnia/app/backend
DATA=$APP/data
TLS=/opt/somnia/tls
REPO=xiaoheiyaya/somnia_-station
SUDO='sudo -n'

result() { printf 'RESULT\t%s\t%s\t%s\n' "$1" "$2" "$(printf '%s' "$3" | tr '\t\n' '  ')"; }
info() { printf 'INFO\t%s\t%s\n' "$1" "$(printf '%s' "$2" | tr '\t\n' '  ')"; }
# 把多行输出压成一行
flat() { tr '\n' ';' | sed 's/; */; /g; s/; *$//'; }
# 整行精确匹配
has() { grep -qxF -- "$1" <<<"$2"; }

if $SUDO true 2>/dev/null; then sudo_ok=1; else sudo_ok=0; fi
if [ "$sudo_ok" = 0 ]; then info Y-1 'ubuntu 不能免密 sudo，需要 root 的只读项都记 SKIP'; fi
# 需要 root 的只读项：sudo -n 不可用时记 SKIP 并返回 1，用法 `need_sudo Y-27 查看文件权限 && { … }`
need_sudo() {
  if [ "$sudo_ok" = 1 ]; then return 0; fi
  result "$1" SKIP "sudo -n 不可用，没有$2"
  return 1
}

# ---- Y-1 两个单元已启用、运行时属性与单元文件一致 ----
enabled=$(systemctl is-enabled somnia somnia-vmq 2>&1 | flat)
info Y-1 "is-active: $(systemctl is-active somnia somnia-vmq 2>&1 | flat)"
if [ "$enabled" = 'enabled; enabled' ]; then result Y-1 PASS 'somnia、somnia-vmq 都是 enabled'; else result Y-1 FAIL "is-enabled: $enabled"; fi
# 单元文件原文交给本机与快照比对
for unit in somnia somnia-vmq; do
  echo "BEGIN_UNIT $unit"; systemctl cat "$unit" --no-pager 2>&1; echo "END_UNIT $unit"
done
dropins=$(ls /etc/systemd/system/somnia.service.d /etc/systemd/system/somnia-vmq.service.d 2>/dev/null | flat)
if [ -z "$dropins" ]; then result Y-1 PASS '没有 drop-in 覆盖'; else result Y-1 FAIL "有 drop-in：$dropins"; fi

props=$(systemctl show somnia -p User -p Restart -p RestartUSec -p ExecStart --no-pager)
vmqprops=$(systemctl show somnia-vmq -p User -p Restart -p RestartUSec -p MemoryMax --no-pager)
problems=''
has 'User=somnia' "$props" || problems="$problems somnia 的 User 不是 somnia；"
has 'Restart=always' "$props" || problems="$problems somnia 的 Restart 不是 always；"
grep -qxE 'RestartUSec=(3|3\.0+)s' <<<"$props" || problems="$problems somnia 的 RestartSec 不是 3 秒；"
for flag in '--port 443' "--ssl-certfile $TLS/fullchain.pem" "--ssl-keyfile $TLS/privkey.pem"; do
  grep -qF -- "$flag" <<<"$props" || problems="$problems somnia 的 ExecStart 缺少 $flag；"
done
has 'User=somnia-vmq' "$vmqprops" || problems="$problems somnia-vmq 的 User 不是 somnia-vmq；"
has 'Restart=always' "$vmqprops" || problems="$problems somnia-vmq 的 Restart 不是 always；"
grep -qxE 'RestartUSec=(5|5\.0+)s' <<<"$vmqprops" || problems="$problems somnia-vmq 的 RestartSec 不是 5 秒；"
grep -qxE 'MemoryMax=(503316480|480(\.0+)?M)' <<<"$vmqprops" || problems="$problems somnia-vmq 的 MemoryMax 不是 480M；"
if [ -z "$problems" ]; then result Y-1 PASS '运行时属性与单元文件一致'; else result Y-1 FAIL "运行时属性：$problems"; fi
info Y-1 "$(flat <<<"$props")"
info Y-1 "$(flat <<<"$vmqprops")"

# ---- Y-5 续期定时器与已发布的证书 ----
timer_state=$(systemctl is-active snap.certbot.renew.timer 2>&1)
next_trigger=$(systemctl show snap.certbot.renew.timer -p NextElapseUSecRealtime --value 2>/dev/null)
if [ "$timer_state" = active ] && [ -n "$next_trigger" ] && [ "$next_trigger" != n/a ]; then
  result Y-5 PASS "续期定时器 active，下次触发：$next_trigger"
else
  result Y-5 FAIL "续期定时器 $timer_state，下次触发：${next_trigger:-未知}"
fi
cert=$(openssl x509 -in "$TLS/fullchain.pem" -noout -dates -serial -issuer 2>&1)
notafter=$(sed -n 's/^notAfter=//p' <<<"$cert")
if [ -n "$notafter" ]; then
  left=$(( ( $(date -ud "$notafter" +%s) - $(date -u +%s) ) / 3600 ))
  if [ "$left" -ge 24 ]; then result Y-5 PASS "已发布证书剩余 $left 小时（notAfter=$notafter）"; else result Y-5 FAIL "已发布证书剩余不足 24 小时：$left 小时（notAfter=$notafter）"; fi
else
  result Y-5 FAIL "读不到已发布证书：$(flat <<<"$cert")"
fi
info Y-5 "已发布证书：$(flat <<<"$cert")"

# ---- Y-8 续期失败能被发现 ----
onfailure=$(systemctl show snap.certbot.renew.service -p OnFailure --value 2>/dev/null)
recent=$(journalctl -u snap.certbot.renew.service -n 8 --no-pager 2>/dev/null | flat)
info Y-8 "续期任务最近的日志：$recent"
if grep -q 'Deactivated successfully' <<<"$recent"; then
  if [ -n "$onfailure" ]; then result Y-8 PASS "最近一次续期任务成功；失败告警单元：$onfailure"; else result Y-8 WARN '最近一次续期任务成功，但没有失败告警（OnFailure 为空，测试文档 003 BUG-08）'; fi
else
  result Y-8 FAIL "续期任务最近一次没有成功结束：$recent"
fi
if need_sudo Y-8 '查看续期日志'; then
  # 目录只有 root 可读，通配符交给 grep -r 去展开
  errout=$($SUDO grep -rl 'ERROR' /var/log/letsencrypt/ 2>&1); errrc=$?
  case $errrc in
    0) result Y-8 FAIL "续期日志里有 ERROR：$(flat <<<"$errout")";;
    1) result Y-8 PASS '续期日志里没有 ERROR';;
    *) result Y-8 SKIP "续期日志读取失败（grep 退出码 $errrc）：$(flat <<<"$errout")";;
  esac
fi

# ---- Y-9 服务器上没有 tests/，/tmp 里没有发布残留 ----
if [ -d "$APP/tests" ]; then result Y-9 FAIL "服务器上有 $APP/tests"; else result Y-9 PASS '服务器上没有 tests/'; fi
# systemd-private-* 是 PrivateTmp=yes 给两个服务建的私有临时目录，不是发布残留
leftover=$(ls /tmp 2>/dev/null | grep -i -E 'somnia|deploy_|enable_tls|vmq' | grep -v '^systemd-private-' | flat)
if [ -z "$leftover" ]; then result Y-9 PASS '/tmp 里没有残留的代码包和脚本'; else result Y-9 FAIL "/tmp 里有发布残留：$leftover"; fi

# ---- Y-13 发布脚本自带的自检：服务器本机健康检查 ----
code=$(curl -sk -m 8 -o /dev/null -w '%{http_code}' https://127.0.0.1/api/v1/health)
if [ "$code" = 200 ]; then result Y-13 PASS '服务器本机健康检查 200'; else result Y-13 FAIL "服务器本机健康检查返回 $code"; fi

# ---- Y-15 备份 ----
scheduled=$( { systemctl list-timers --all --no-pager --no-legend 2>/dev/null; crontab -l 2>/dev/null; $SUDO crontab -l 2>/dev/null
  ls /etc/cron.d /etc/cron.daily /etc/cron.weekly 2>/dev/null; } | grep -i somnia | flat)
newest=''
if need_sudo Y-15 '查看备份目录'; then
  newest=$($SUDO find /var/backups/somnia -maxdepth 2 -type f -printf '%TY-%Tm-%Td %TH:%TM %p\n' 2>/dev/null | sort | tail -n 2 | flat)
  info Y-15 "备份目录：$($SUDO ls -la /var/backups/somnia 2>&1 | flat)"
  info Y-15 "占用：$($SUDO du -sh "$DATA" "$DATA/uploads" /opt/somnia/vmq/data 2>&1 | flat)"
fi
if [ -n "$scheduled" ]; then
  result Y-15 PASS "有与 Somnia 相关的定时任务：$scheduled"
elif [ "$sudo_ok" = 0 ]; then
  result Y-15 WARN '没有与 Somnia 相关的定时任务；sudo -n 不可用，看不到 /var/backups/somnia 里有没有手工备份'
elif [ -n "$newest" ]; then
  result Y-15 WARN "没有定时备份，只有手工备份，最近的：$newest（测试文档 003 BUG-05）"
else
  result Y-15 FAIL '没有任何 Somnia 的备份任务和备份文件（测试文档 003 BUG-05）'
fi

# ---- Y-22 日志 ----
journal_lines=$(journalctl -u somnia --no-pager 2>/dev/null | wc -l)
first_line=$(journalctl -u somnia --no-pager -o short-iso 2>/dev/null | sed -n '1p' | cut -c1-19)
if [ "${journal_lines:-0}" -gt 0 ]; then
  result Y-22 PASS "journalctl -u somnia 可读，共 $journal_lines 行，最早一条 $first_line"
else
  result Y-22 FAIL '读不到 somnia 的 journal'
fi
info Y-22 "journald 占用：$(journalctl --disk-usage 2>/dev/null | flat)"
limits=$(systemd-analyze cat-config systemd/journald.conf 2>/dev/null | grep -E '^(SystemMaxUse|MaxRetentionSec)=' | flat)
info Y-22 "journald 上限：${limits:-没有显式设置，按 systemd 默认值轮转（测试文档 003 DIFF-02）}"
if need_sudo Y-22 '查看应用日志目录'; then info Y-22 "应用日志目录：$($SUDO ls -la "$DATA/logs" 2>&1 | flat)"; fi
info Y-22 "logrotate.d：$(ls /etc/logrotate.d 2>/dev/null | flat)"

# ---- Y-23 磁盘与内存 ----
disk_use=$(df -P / | awk 'NR==2{print $5}')
inode_use=$(df -Pi / | awk 'NR==2{print $5}')
if [ "${disk_use%\%}" -lt 80 ] && [ "${inode_use%\%}" -lt 80 ]; then
  result Y-23 PASS "根分区 ${disk_use}、inode ${inode_use}，都低于 80%"
else
  result Y-23 FAIL "根分区 ${disk_use}、inode ${inode_use}（预期都低于 80%）"
fi
info Y-23 "$(df -h / | flat)"
if need_sudo Y-23 '统计数据目录大小'; then
  info Y-23 "占用：$($SUDO du -sh "$DATA" "$DATA/uploads" /opt/somnia/vmq/data /opt/somnia/venv 2>&1 | flat)"
fi
info Y-23 "内存：$(free -h | flat)"

# ---- Y-24 时间同步（与本机的偏差由 server_inspect.py 单独取一次服务器时间来比） ----
synced=$(timedatectl show -p NTPSynchronized --value 2>/dev/null)
zone=$(timedatectl show -p Timezone --value 2>/dev/null)
if [ "$synced" = yes ] && [ "$zone" = Asia/Shanghai ]; then
  result Y-24 PASS "系统时钟已同步，时区 $zone"
else
  result Y-24 FAIL "NTPSynchronized=$synced，时区 $zone（预期已同步、Asia/Shanghai）"
fi

# ---- Y-25 资源隔离；Y-26、Y-30 监听端口 ----
mem_now=$(systemctl show somnia-vmq -p MemoryCurrent --value)
mem_peak=$(systemctl show somnia-vmq -p MemoryPeak --value)
if grep -qxE 'MemoryMax=503316480' <<<"$vmqprops" && [ "${mem_now:-infinity}" != infinity ] && [ "$mem_now" -lt 503316480 ]; then
  result Y-25 PASS "Vmq 的内存上限 480M，当前 $(( mem_now / 1048576 )) MB、峰值 $(( ${mem_peak:-0} / 1048576 )) MB"
else
  result Y-25 FAIL "Vmq 的 MemoryMax 或占用不符合预期：$(flat <<<"$vmqprops")，MemoryCurrent=$mem_now（预期上限 503316480 且占用低于上限）"
fi
port80=''
if need_sudo Y-26 '列出监听端口'; then
  listeners=$($SUDO ss -tlnpH 2>/dev/null)
  mainpid=$(systemctl show somnia -p MainPID --value)
  vmqpid=$(systemctl show somnia-vmq -p MainPID --value)
  bad=''; summary=''
  while IFS= read -r line; do
    [ -n "$line" ] || continue
    addr=$(awk '{print $4}' <<<"$line")
    pid=$(sed -n 's/.*pid=\([0-9]*\).*/\1/p' <<<"$line")
    proc=$(sed -n 's/.*users:(("\([^"]*\)".*/\1/p' <<<"$line")
    summary="$summary $addr(${proc:-?} ${pid})"
    case "$addr" in *:80) port80="$port80 $addr";; esac
    if [ "$pid" = "$mainpid" ]; then
      case "$addr" in 0.0.0.0:443|'*':443|'[::]':443) ;; *) bad="$bad 后端监听在 $addr；";; esac
    fi
    if [ "$pid" = "$vmqpid" ]; then
      case "$addr" in 127.0.0.1:18080|'[::ffff:127.0.0.1]':18080|'[::1]':18080) ;; *) bad="$bad Vmq 监听在 $addr；";; esac
    fi
  done <<<"$listeners"
  info Y-26 "TCP 监听：$summary"
  udp=$($SUDO ss -ulnpH 2>/dev/null | grep -E ':8123\b' | awk '{print $4}' | flat)
  info Y-26 "UDP 自动发现监听：${udp:-无}（测试文档 003 DIFF-07：后端在所有网卡应答，靠安全组拦住）"
  if [ -z "$bad" ]; then result Y-26 PASS '后端只监听 0.0.0.0:443，Vmq 只在回环地址的 18080'; else result Y-26 FAIL "$bad"; fi
else
  result Y-30 SKIP 'sudo -n 不可用，没有查 80 端口监听'
fi
if [ -n "$listeners" ]; then
  if [ -z "$port80" ]; then result Y-30 PASS '没有 80 端口监听'; else result Y-30 FAIL "有 80 端口监听：$port80"; fi
fi
info Y-25 "同机服务：docker 容器 $(docker ps -q 2>/dev/null | wc -l) 个，运行中的 systemd 服务 $(systemctl list-units --type=service --state=running --no-pager --no-legend 2>/dev/null | wc -l) 个"

# ---- Y-27 敏感文件权限 ----
if need_sudo Y-27 '查看文件权限'; then
  statout=$($SUDO stat -c '%a %U:%G %n' /opt/somnia/vmq/credentials.json /opt/somnia/vmq/vmq.env "$DATA" "$DATA/secret.key" \
    "$TLS/privkey.pem" "$TLS/fullchain.pem" /opt/somnia/vmq/data /etc/systemd/system/somnia.service /etc/systemd/system/somnia-vmq.service 2>&1)
  info Y-27 "权限：$(flat <<<"$statout")"
  mode_of() { awk -v f="$1" '$3==f{print $1}' <<<"$statout"; }
  owner_of() { awk -v f="$1" '$3==f{print $2}' <<<"$statout"; }
  wide=''
  for f in /opt/somnia/vmq/credentials.json /opt/somnia/vmq/vmq.env; do
    if [ "$(mode_of "$f")" != 600 ] || [ "$(owner_of "$f")" != root:root ]; then wide="$wide $f 是 $(mode_of "$f") $(owner_of "$f")；"; fi
  done
  if [ "$(mode_of "$DATA")" != 750 ] || [ "$(owner_of "$DATA")" != somnia:somnia ]; then wide="$wide data 是 $(mode_of "$DATA") $(owner_of "$DATA")；"; fi
  [ "$(mode_of "$TLS/privkey.pem")" = 600 ] || wide="$wide privkey.pem 是 $(mode_of "$TLS/privkey.pem")；"
  if [ -z "$wide" ]; then result Y-27 PASS '凭据 600 root、data 750 somnia、私钥 600'; else result Y-27 FAIL "$wide"; fi
  key_mode=$(mode_of "$DATA/secret.key")
  if [ "$key_mode" = 600 ]; then result Y-27 PASS 'secret.key 是 600'; else result Y-27 WARN "secret.key 是 $key_mode，靠父目录 750 挡住（测试文档 003 DIFF-03，建议收紧为 600）"; fi
  world=$($SUDO find /opt/somnia -xdev -perm -0002 -not -path '*/venv/*' 2>/dev/null | flat)
  if [ -z "$world" ]; then result Y-27 PASS '没有全局可写文件'; else result Y-27 FAIL "全局可写：$world"; fi
fi

# ---- Y-28 进程身份与加固项 ----
# 同机别的服务也在跑 uvicorn，只认 Somnia 自己的启动命令
psout=$(ps -eo user:20,pid,cmd | grep -E 'uvicorn somnia\.main:app|/opt/somnia/vmq/vmq\.war' | grep -v grep)
uuser=$(grep uvicorn <<<"$psout" | awk '{print $1}' | sort -u | flat)
vuser=$(grep 'vmq\.war' <<<"$psout" | awk '{print $1}' | sort -u | flat)
if [ "$uuser" = somnia ] && [ "$vuser" = somnia-vmq ]; then
  result Y-28 PASS '后端以 somnia 运行，Vmq 以 somnia-vmq 运行'
else
  result Y-28 FAIL "uvicorn 的用户：${uuser:-无}；vmq.war 的用户：${vuser:-无}"
fi
hard=$(systemctl show somnia -p NoNewPrivileges -p ProtectSystem -p ProtectHome -p PrivateTmp -p CapabilityBoundingSet \
  -p AmbientCapabilities -p ReadWritePaths --no-pager)
weak=''
has 'NoNewPrivileges=yes' "$hard" || weak="$weak NoNewPrivileges；"
has 'ProtectSystem=strict' "$hard" || weak="$weak ProtectSystem；"
has 'ProtectHome=yes' "$hard" || weak="$weak ProtectHome；"
has 'PrivateTmp=yes' "$hard" || weak="$weak PrivateTmp；"
has 'ReadWritePaths=/opt/somnia/app/backend/data' "$hard" || weak="$weak ReadWritePaths；"
for prop in CapabilityBoundingSet AmbientCapabilities; do
  caps=$(sed -n "s/^$prop=//p" <<<"$hard")
  if [ "$(printf '%s\n' $caps | wc -l)" = 1 ] && grep -qi 'net_bind_service' <<<"$caps"; then :; else weak="$weak $prop=$caps；"; fi
done
if [ -z "$weak" ]; then result Y-28 PASS '加固项生效，能力集只有 CAP_NET_BIND_SERVICE'; else result Y-28 FAIL "加固项：$weak"; fi
info Y-28 "$(flat <<<"$hard")"
shells=''
while IFS=: read -r name _ _ _ _ _ shell; do
  case "$name" in somnia|somnia-vmq) shells="$shells $name=$shell";; esac
done < /etc/passwd
info Y-28 "账号：$(id somnia 2>&1)；$(id somnia-vmq 2>&1)；登录 shell：${shells:-查不到}"
if need_sudo Y-28 '查看 sudo 权限'; then
  for account in somnia somnia-vmq; do
    if $SUDO -l -U "$account" 2>&1 | grep -q 'not allowed'; then result Y-28 PASS "$account 没有 sudo 权限"; else result Y-28 WARN "$account 可能有 sudo 权限：$($SUDO -l -U "$account" 2>&1 | flat)"; fi
  done
  info Y-28 "暴露度评分：$($SUDO systemd-analyze security somnia --no-pager 2>&1 | tail -n 1)"
fi

# ---- Y-29 服务器出站访问 Gitee ----
gitee_api=$(curl -s -m 15 -o /dev/null -w '%{http_code}' "https://gitee.com/api/v5/repos/$REPO/releases/latest")
if [ "$gitee_api" = 200 ]; then result Y-29 PASS '服务器能访问 Gitee API（200）'; else result Y-29 WARN "服务器访问 Gitee API 返回 ${gitee_api:-000}（被限流或出站受限时会出现）"; fi
foruda_rc=0; foruda=$(curl -s -m 15 -o /dev/null -w '%{http_code}' https://foruda.gitee.com/) || foruda_rc=$?
if [ "$foruda_rc" = 0 ]; then
  result Y-29 PASS "服务器能与 foruda.gitee.com 建立 HTTPS 连接（HTTP ${foruda:-000}，根路径 404 属正常）"
else
  result Y-29 FAIL "服务器连不上 foruda.gitee.com（curl 退出码 $foruda_rc）"
fi

# ---- Y-6 续期演练：只在第一个参数是 --dry-run 时做 ----
if [ "${1:-}" = --dry-run ]; then
  if ! need_sudo Y-6 '执行 certbot renew --dry-run'; then
    :
  elif [ -n "$port80" ]; then
    result Y-6 SKIP "80 端口有监听：$port80"
  else
    next_ts=$(date -d "$next_trigger" +%s 2>/dev/null || echo 0)
    gap=$(( next_ts - $(date +%s) ))
    if [ "$gap" -lt 900 ]; then
      result Y-6 SKIP "续期定时任务 ${gap} 秒后会触发，现在不做演练"
    else
      before=$(systemctl show somnia -p ActiveEnterTimestamp --value)
      before_serial=$(openssl x509 -in "$TLS/fullchain.pem" -noout -serial | sed -n 's/^serial=//p')
      started=$SECONDS
      dryout=$($SUDO certbot renew --cert-name "$IP" --dry-run </dev/null 2>&1); dryrc=$?
      after=$(systemctl show somnia -p ActiveEnterTimestamp --value)
      after_serial=$(openssl x509 -in "$TLS/fullchain.pem" -noout -serial | sed -n 's/^serial=//p')
      port80_after=$($SUDO ss -tlnH 2>/dev/null | awk '{print $4}' | grep -E ':80$' | flat)
      info Y-6 "dry-run 用时 $(( SECONDS - started )) 秒，退出码 $dryrc：$(flat <<<"$dryout" | cut -c1-400)"
      if [ "$dryrc" = 0 ] && grep -q 'Congratulations, all simulated renewals succeeded' <<<"$dryout" \
        && [ "$before" = "$after" ] && [ -z "$port80_after" ] && [ "$before_serial" = "$after_serial" ]; then
        result Y-6 PASS "续期演练成功；服务没有重启（ActiveEnterTimestamp 仍是 $after），80 端口已释放，线上证书序列号不变"
      else
        result Y-6 FAIL "续期演练不符合预期：退出码 $dryrc，ActiveEnterTimestamp $before -> $after，80 端口 ${port80_after:-无}，证书序列号 $before_serial -> $after_serial"
      fi
    fi
  fi
fi

exit 0
