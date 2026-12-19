"""Read-only inspection of the Somnia cloud server（测试文档 003 的只读用例）。

用法（在 Git Bash 里、仓库根目录下执行）：
    python app/backend/tests/server_inspect.py [--external-only] [--server-only] [--dry-run] [--json]

外网探测从本机直接访问线上：健康检查与证书链（Y-5、Y-13、Y-21）、下载入口的安装包（Y-18）、
明文入口与端口暴露面（Y-26、Y-30）、更新接口（Y-29）、最近一次发布包的内容（Y-9）。
服务器部分把同目录的 server_inspect_server.sh 经 tmp_deploy_scripts/remote.sh 从 stdin 传过去执行，
不上传文件、不留残留；本机没有 remote.sh 或 Git Bash 时整段跳过。Y-6 的续期演练要加 --dry-run 才做。
Y-19（手机安装）、Y-21 的手机移动网络、Y-26 的云安全组仍要人工，这里只记 SKIP。

只用标准库，不依赖 Android build-tools；访问线上时不走系统代理。退出码：0 没有 FAIL，1 有 FAIL，2 用法或环境错误。
"""
import argparse
import hashlib
import io
import json
import os
import re
import shutil
import socket
import ssl
import struct
import subprocess
import sys
import tarfile
import time
import urllib.error
import urllib.request
import zipfile
from datetime import datetime, timezone
from pathlib import Path

TESTS_DIR = Path(__file__).resolve().parent
ROOT = TESTS_DIR.parents[2]
HOST = os.environ.get('SOMNIA_DEPLOY_HOST', '123.207.16.185')
BASE = 'https://' + HOST
TABLE_CODE = 't-a1b2c3'
PACKAGE = 'com.somnia.station'
SIGNING_CERT = '190da491a87fe746b46c833fb01d8cf7197f9d2c715935932b0317299a0395a7'
RANK = {'FAIL': 0, 'WARN': 1, 'PASS': 2, 'SKIP': 3}
DIRECT = urllib.request.build_opener(urllib.request.ProxyHandler({}))
RESULTS = []


def record(case, status, detail):
    """登记一条结果；status 取 PASS / WARN / FAIL / SKIP / INFO。"""
    RESULTS.append({'case': case, 'status': status, 'detail': ' '.join(str(detail).split())})


def http(url, timeout=15):
    """GET，返回 (状态码, 响应体)。连不上或证书校验不过时状态码是 '000'，响应体是原因。"""
    request = urllib.request.Request(url, headers={'User-Agent': 'somnia-inspect'})
    try:
        with DIRECT.open(request, timeout=timeout) as response:
            return response.status, response.read()
    except urllib.error.HTTPError as error:
        return error.code, error.read() if error.fp else b''
    except (urllib.error.URLError, OSError) as error:
        return '000', str(getattr(error, 'reason', error)).encode()


def data_of(body):
    """解包 {code, message, data}；不是 JSON 时返回 None。"""
    try:
        payload = json.loads(body)
    except ValueError:
        return None
    return payload.get('data') if isinstance(payload, dict) and 'data' in payload else payload


def tcp_reachable(port):
    try:
        with socket.create_connection((HOST, port), timeout=4):
            return True
    except OSError:
        return False


def udp_answers(port):
    """向 port 发一帧自动发现请求；True 表示有应答。"""
    try:
        with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as udp:
            udp.settimeout(3)
            udp.sendto(b'SOMNIA_STATION_DISCOVER', (HOST, port))
            udp.recvfrom(1024)
            return True
    except OSError:
        return False


def apk_manifest(data):
    """从 APK 的二进制 AndroidManifest.xml 里读出 <manifest> 节点的属性，返回 {属性名: 值}。"""
    with zipfile.ZipFile(io.BytesIO(data)) as apk:
        xml = apk.read('AndroidManifest.xml')
    def u16(at): return struct.unpack_from('<H', xml, at)[0]
    def u32(at): return struct.unpack_from('<I', xml, at)[0]
    # 8 字节文件头之后是字符串池：偏移 36 起是每条字符串相对 stringsStart 的偏移；0x100 表示字符串按 UTF-8 存
    strings, start, utf8 = [], 8 + u32(28), u32(24) & 0x100
    for index in range(u32(16)):
        cursor = start + u32(36 + 4 * index)
        if utf8:
            # 字符数和字节数各是一个变长整数：最高位为 1 时占两个字节
            chars, width = (xml[cursor], 1) if xml[cursor] < 0x80 else (((xml[cursor] & 0x7f) << 8) | xml[cursor + 1], 2)
            cursor += width
            size, width = (xml[cursor], 1) if xml[cursor] < 0x80 else (((xml[cursor] & 0x7f) << 8) | xml[cursor + 1], 2)
            strings.append(xml[cursor + width:cursor + width + size].decode('utf-8'))
        else:
            size, width = (u16(cursor), 2) if u16(cursor) < 0x8000 else (((u16(cursor) & 0x7fff) << 16) | u16(cursor + 2), 4)
            strings.append(xml[cursor + width:cursor + width + size * 2].decode('utf-16-le'))
    chunk = 8
    while 0 < chunk < len(xml):
        size = u32(chunk + 4)
        if u16(chunk) == 0x0102:  # START_ELEMENT；根节点就是 <manifest>
            attributes = {}
            for index in range(u16(chunk + 28)):
                attr = chunk + 16 + u16(chunk + 24) + index * u16(chunk + 26)
                name, kind, value = strings[u32(attr + 4)], xml[attr + 15], u32(attr + 16)
                attributes[name] = strings[value] if kind == 0x03 else value  # 0x03 是字符串，其余按整数
            return attributes
        chunk += size
    return {}


def apk_signing_cert(data):
    """返回 APK 签名方案 v2 / v3 里第一个签名者的证书（DER）；没有签名块时返回 None。"""
    eocd = data.rfind(b'PK\x05\x06')
    central = struct.unpack_from('<I', data, eocd + 16)[0]
    # 签名块紧挨在中央目录之前：末尾是 8 字节的块长度（不含这 8 字节本身，含后面的魔数）和 16 字节魔数
    size = struct.unpack_from('<Q', data, central - 24)[0]
    block = central - 8 - size
    if data[central - 16:central] != b'APK Sig Block 42' or struct.unpack_from('<Q', data, block)[0] != size:
        return None
    cursor = block + 8
    while cursor < central - 24:
        length, kind = struct.unpack_from('<QI', data, cursor)
        if kind in (0x7109871a, 0xf05368c0, 0x1b93ad61):  # v2、v3、v3.1 的开头结构相同
            return first_certificate(data[cursor + 12:cursor + 8 + length])
        cursor += 8 + length
    return None


def first_certificate(buf):
    """逐层剥掉「4 字节长度前缀」：signers → 第一个 signer → signed data，跳过 digests 后是 certificates，再取第一张证书。"""
    def take(buf):
        return buf[4:4 + struct.unpack_from('<I', buf)[0]]
    signed = take(take(take(buf)))
    return take(take(signed[4 + struct.unpack_from('<I', signed)[0]:]))


# ---- 外网探测 ----

def check_health():
    """Y-21 ①③、Y-13 ②：外网健康检查。返回健康检查里的 version。"""
    started = time.time()
    status, body = http(BASE + '/api/v1/health')
    data = data_of(body)
    if status != 200 or not isinstance(data, dict):
        detail = f'外网健康检查 {status}：{body[:200]!r}'
        record('Y-21', 'FAIL', detail); record('Y-13', 'FAIL', detail); return None
    try:
        skew = abs((datetime.fromisoformat(data['time'].replace('Z', '+00:00')) - datetime.now(timezone.utc)).total_seconds())
    except (KeyError, TypeError, ValueError):
        skew = None
    skew_text = f'，服务器时间与本机相差 {skew:.0f} 秒' if skew is not None else ''
    detail = (f'外网健康检查 200（{time.time() - started:.1f} 秒，证书校验通过），status={data.get("status")}，'
              f'version={data.get("version")}{skew_text}')
    record('Y-21', 'PASS' if data.get('status') == 'up' and skew is not None and skew < 60 else 'FAIL', detail)
    record('Y-13', 'PASS', detail)
    record('Y-21', 'SKIP', '手机移动网络下的可达性需要人工确认')
    return data.get('version')


def check_certificate():
    """Y-5 ③：外网证书链校验。返回 (序列号, 到期时间)，供与服务器上已发布的证书比对。"""
    try:
        with socket.create_connection((HOST, 443), timeout=15) as raw:
            with ssl.create_default_context().wrap_socket(raw, server_hostname=HOST) as tls:
                cert = tls.getpeercert()
    except OSError as error:
        record('Y-5', 'FAIL', f'外网证书链校验或连接失败：{error}'); return None
    left = (ssl.cert_time_to_seconds(cert['notAfter']) - time.time()) / 3600
    record('Y-5', 'PASS' if left >= 24 else 'FAIL',
           f"外网证书链校验通过，notBefore {cert['notBefore']}，notAfter {cert['notAfter']}，剩余 {left:.0f} 小时")
    return cert['serialNumber'], cert['notAfter']


def compare_certificate(external, server_text):
    """Y-5 ④：外网看到的证书应与服务器上已发布的是同一张。"""
    serial, not_after = re.search(r'serial=([0-9A-Fa-f]+)', server_text), re.search(r'notAfter=([^;]+)', server_text)
    if not external or not server_text:
        return
    if not serial or not not_after:
        record('Y-5', 'SKIP', '服务器上读不到已发布证书的信息，没有比对'); return
    same = int(serial.group(1), 16) == int(external[0], 16) and not_after.group(1).strip() == external[1]
    detail = '外网证书与服务器上已发布证书的序列号、到期日一致' if same else \
        f'外网证书与服务器上的不是同一张：外网 {external}，服务器 serial={serial.group(1)} notAfter={not_after.group(1)}'
    record('Y-5', 'PASS' if same else 'FAIL', detail)


def check_plaintext():
    """Y-30 ②、Y-26 ②：明文 HTTP 必须连不上。"""
    outcomes = [(path, http('http://' + HOST + path, timeout=8)[0]) for path in ('/api/v1/health', '/m/', '/t/' + TABLE_CODE)]
    opened = [path for path, code in outcomes if code != '000']
    detail = '明文 HTTP ' + '、'.join(f'{path}={code}' for path, code in outcomes)
    for case in ('Y-30', 'Y-26'):
        record(case, 'FAIL' if opened else 'PASS', detail + ('，预期都是 000' if opened else '，都连不上'))


def check_exposure():
    """Y-26 ③④：从外网探测不该暴露的端口。"""
    for port, name in ((18080, 'Vmq'), (8123, '自动发现 TCP')):
        opened = tcp_reachable(port)
        record('Y-26', 'FAIL' if opened else 'PASS', f'外网 TCP {port}（{name}）' + ('能连通' if opened else '不通'))
    answered = udp_answers(8123)
    record('Y-26', 'WARN' if answered else 'PASS', '外网 UDP 8123 有自动发现应答（测试文档 003 DIFF-07：后端在所有网卡应答，应靠安全组拦住）'
           if answered else '外网 UDP 8123 无应答')
    ssh_open = tcp_reachable(22)
    record('Y-26', 'PASS' if ssh_open else 'WARN', '外网 TCP 22（运维端口）' + ('可连通' if ssh_open else '不通'))
    for port in (8080, 18083):
        if tcp_reachable(port):
            record('Y-26', 'WARN', f'外网 TCP {port} 能连通：同机其他服务的端口对公网开放，是否有意需要你在控制台核对安全组（测试文档 003 DIFF-04）')
        else:
            record('Y-26', 'PASS', f'外网 TCP {port} 不通')
    record('Y-26', 'SKIP', '云安全组入站规则需要你在腾讯云控制台核对，预期只放行 443 和 22')


def check_pages():
    """Y-30 ③：HTTPS 取回的页面源码里不应有明文 http:// 地址。"""
    for path in ('/m/', '/t/' + TABLE_CODE):
        status, body = http(BASE + path)
        if status != 200:
            record('Y-30', 'FAIL', f'{path} 返回 {status}'); continue
        found = sorted({match.decode() for match in re.findall(rb'http://[\w.\-]+', body)})
        detail = f'{path} 页面源码里有明文 http:// 地址：{" ".join(found)}' if found else f'{path} 页面源码里没有明文 http:// 地址'
        record('Y-30', 'FAIL' if found else 'PASS', detail)


def check_update():
    """Y-29 ③：外网请求更新接口。成功时返回 stable 渠道的信息。"""
    status, body = http(BASE + '/api/v1/app/update?channel=stable')
    try:
        payload = json.loads(body)
    except ValueError:
        payload = {}
    stable = payload.get('data') if isinstance(payload, dict) else None
    if status == 200 and payload.get('code') == 0 and isinstance(stable, dict):
        record('Y-29', 'PASS', f"更新接口 code=0，stable 是 {stable.get('versionName')} / {stable.get('versionCode')}")
        return stable
    record('Y-29', 'FAIL', f'更新接口 HTTP {status}，code={payload.get("code")}（{payload.get("message")}）')


def check_apk(stable):
    """Y-18 ①～⑤：下载入口的安装包。版本号读自二进制清单，签名证书取自 APK 签名块。"""
    status, body = http(BASE + '/download/SomniaStation.apk', timeout=120)
    if status != 200:
        record('Y-18', 'FAIL', f'下载 /download/SomniaStation.apk 返回 {status}'); return
    digest = hashlib.sha256(body).hexdigest()
    if stable is None:
        record('Y-18', 'WARN', f'下载 200，{len(body)} 字节，sha256 {digest[:12]}…，更新接口不可用，没法比对哈希')
    else:
        same = stable.get('sha256') == digest
        record('Y-18', 'PASS' if same else 'FAIL',
               f'下载 200，{len(body)} 字节，sha256 {digest[:12]}…，与更新接口返回的 sha256 ' + ('一致' if same else '不一致'))
    try:
        manifest, certificate = apk_manifest(body), apk_signing_cert(body)
    except (IndexError, KeyError, ValueError, struct.error, zipfile.BadZipFile) as error:
        record('Y-18', 'FAIL', f'解析不了这个 APK：{error!r}'); return
    name, code, version = manifest.get('package'), manifest.get('versionCode'), manifest.get('versionName')
    same = bool(stable) and version == stable.get('versionName') and code == stable.get('versionCode')
    detail = f'包名 {name}，versionName={version}，versionCode={code}'
    if name != PACKAGE:
        record('Y-18', 'FAIL', detail)
    elif same:
        record('Y-18', 'PASS', detail + '，与更新接口的 stable 一致')
    else:
        expected = f"{stable.get('versionName')} / {stable.get('versionCode')}" if stable else '未知'
        record('Y-18', 'WARN', f'{detail}，与更新接口的 stable（{expected}）不一致，入口可能是旧包（按测试文档 003 Y-20 同步）')
    if certificate is None:
        record('Y-18', 'WARN', '安装包没有 v2 / v3 签名块，这里核对不了签名证书（可用 apksigner verify --print-certs）')
    elif hashlib.sha256(certificate).hexdigest() == SIGNING_CERT:
        record('Y-18', 'PASS', '签名证书是现行正式签名')
    else:
        record('Y-18', 'FAIL', f'签名证书不是现行正式签名：{hashlib.sha256(certificate).hexdigest()[:16]}…')


def check_release_package():
    """Y-9 ①～③：本机最近一次发布的代码包里不该有运行数据和密钥，顾客端构建要在。"""
    package = ROOT / 'tmp_deploy_scripts' / 'somnia-backend.tar.gz'
    if not package.is_file():
        record('Y-9', 'SKIP', '本机没有 tmp_deploy_scripts/somnia-backend.tar.gz，没有核对发布包内容'); return
    with tarfile.open(package) as tar:
        names = tar.getnames()
    secrets = ('.pyc', '.key', '.pem', '.env', '.jks')
    forbidden = [name for name in names if Path(name).parts[0] in ('data', 'tests') or {'__pycache__', '.mimosa'} & set(Path(name).parts)
                 or name.endswith(secrets) or Path(name).name in ('secret.key', 'credentials.json', 'vmq.env')]
    detail = f'发布包 {len(names)} 个条目'
    record('Y-9', 'FAIL' if forbidden else 'PASS',
           detail + (f'，含不该发布的：{" ".join(forbidden[:10])}' if forbidden else '，没有运行数据、测试和密钥文件'))
    missing = [name for name in ('static/flutter/index.html', 'static/flutter/main.dart.js', 'static/flutter/flutter_bootstrap.js')
               if name not in names]
    record('Y-9', 'FAIL' if missing else 'PASS', f'发布包缺少顾客端构建：{" ".join(missing)}' if missing else '顾客端构建的三个文件都在')


def check_version(health_version):
    """Y-9 ⑤：健康检查的 version 与代码里的 VERSION 常量一致。"""
    source = ROOT / 'app' / 'backend' / 'somnia' / 'main.py'
    constant = re.search(r'^VERSION\s*=\s*["\']([^"\']+)', source.read_text(encoding='utf-8'), re.M) if source.is_file() else None
    if health_version is None or not constant:
        record('Y-9', 'SKIP', '没有取到健康检查的 version 或代码里的 VERSION'); return
    same = constant.group(1) == health_version
    record('Y-9', 'PASS' if same else 'FAIL', f'健康检查 version={health_version}，代码里的 VERSION={constant.group(1)}'
           + ('，一致（常量不随发布变化，区分不出版本，见测试文档 003 DIFF-01）' if same else '，不一致'))


def run_external():
    """本机的外网探测。返回外网看到的证书。"""
    version = check_health()
    external_cert = check_certificate()
    check_plaintext(); check_exposure(); check_pages()
    stable = check_update()
    check_release_package(); check_version(version); check_apk(stable)
    record('Y-19', 'SKIP', '手机浏览器下载并安装需要真机，不在巡检范围')
    return external_cert


# ---- 服务器上的只读命令：固定用 bash 调 tmp_deploy_scripts/remote.sh，远端以 bash -s 从 stdin 读脚本 ----

def remote_ready():
    """本机有 remote.sh，且 PATH 上的 bash 是 Git 自带的（System32 里的 bash.exe 是 WSL）。不满足时登记 SKIP。"""
    bash = (shutil.which('bash') or '').replace('\\', '/').lower()
    if not (ROOT / 'tmp_deploy_scripts' / 'remote.sh').is_file():
        record('Y-1', 'SKIP', '本机没有 tmp_deploy_scripts/remote.sh，服务器上的只读项都没有执行')
    elif 'git' not in bash:
        record('Y-1', 'SKIP', f'PATH 上的 bash 不是 Git 自带的（{bash or "找不到"}），请在 Git Bash 里执行；服务器上的只读项都没有执行')
    else:
        return True
    return False


def run_server(dry_run):
    """Y-1、5、8、9、13、15、22～30（可选 Y-6）：在服务器上执行 server_inspect_server.sh。返回单元文件原文。"""
    script = (TESTS_DIR / 'server_inspect_server.sh').read_bytes().replace(b'\r\n', b'\n')
    started = time.time()
    try:
        if dry_run:
            done = subprocess.run(['bash', 'tmp_deploy_scripts/remote.sh', 'bash', '-s', '--', '--dry-run'], cwd=ROOT,
                                  input=script, capture_output=True, timeout=900, shell=False)
        else:
            done = subprocess.run(['bash', 'tmp_deploy_scripts/remote.sh', 'bash', '-s'], cwd=ROOT,
                                  input=script, capture_output=True, timeout=900, shell=False)
    except subprocess.TimeoutExpired:
        record('Y-1', 'FAIL', '服务器巡检 900 秒没有返回'); return {}
    except OSError as error:
        record('Y-1', 'SKIP', f'执行 remote.sh 失败：{error}'); return {}
    text = done.stdout.decode('utf-8', 'replace')
    if not text.strip():
        record('Y-1', 'SKIP', f'remote.sh 没有输出（退出码 {done.returncode}）：{done.stderr.decode("utf-8", "replace")[:300]}'); return {}
    print(f'[server] 服务器只读巡检 {time.time() - started:.1f} 秒', file=sys.stderr)
    return parse_server(text)


def parse_server(text):
    """解析服务器输出：结果行登记，单元文件原文留给 compare_units。"""
    units, current, lines = {}, None, []
    for line in text.splitlines():
        if line.startswith('BEGIN_UNIT '):
            current, lines = line.split()[1], []
        elif line.startswith('END_UNIT'):
            units[current], current = lines, None
        elif current:
            lines.append(line)
        elif line.startswith(('RESULT\t', 'INFO\t')):
            _, case, *rest = line.split('\t')
            record(case, rest[0] if line.startswith('RESULT') else 'INFO', rest[-1])
        elif line.strip():
            print(f'[server] {line}', file=sys.stderr)
    return units


def compare_units(units):
    """Y-1 ②：服务器上的单元文件与本机快照逐行比对（都去掉空行和注释）。"""
    for unit in ('somnia', 'somnia-vmq'):
        snapshot, remote = ROOT / 'tmp_deploy_scripts' / f'{unit}.service', units.get(unit)
        if remote is None:
            record('Y-1', 'SKIP', f'没有取到服务器上的 {unit}.service'); continue
        if not snapshot.is_file():
            record('Y-1', 'SKIP', f'本机没有 {unit}.service 快照，没有比对'); continue
        content = [line for line in remote if line.strip() and not line.startswith('#')]
        expected = [line for line in snapshot.read_text(encoding='utf-8', errors='replace').splitlines() if line.strip() and not line.startswith('#')]
        same = content == expected
        difference = next((f'服务器「{a}」，快照「{b}」' for a, b in zip(content, expected) if a != b),
                          f'行数不同（服务器 {len(content)} 行，快照 {len(expected)} 行）')
        record('Y-1', 'PASS' if same else 'FAIL', f'{unit}.service 与本机快照逐行一致' if same else f'{unit}.service 与本机快照不一致：{difference}')


def check_clock():
    """Y-24 ③：单独取一次服务器时间，与本机时间前后夹逼后比中点。"""
    before = time.time()
    try:
        done = subprocess.run(['bash', 'tmp_deploy_scripts/remote.sh', 'date -u +%s.%N'], cwd=ROOT, capture_output=True, timeout=60, shell=False)
    except (subprocess.SubprocessError, OSError):
        record('Y-24', 'SKIP', '取不到服务器时间'); return
    after = time.time()
    try:
        server_now = float(done.stdout.decode().strip())
    except ValueError:
        record('Y-24', 'SKIP', f'取不到服务器时间：{done.stderr.decode("utf-8", "replace")[:200]}'); return
    offset = server_now - (before + after) / 2
    record('Y-24', 'PASS' if abs(offset) < 1 else 'FAIL',
           f'服务器时间与本机相差 {offset:+.2f} 秒（SSH 往返 {after - before:.2f} 秒，估计误差 ±{(after - before) / 2:.2f} 秒）')


def report():
    """按用例归并：每条用例取最差的一档，其余结果缩进列出。"""
    cases = {}
    for item in RESULTS:
        cases.setdefault(item['case'], []).append(item)
    for case in sorted(cases, key=lambda value: int(value.split('-')[1])):
        items = cases[case]
        verdicts = [item for item in items if item['status'] != 'INFO']
        head = min(verdicts, key=lambda item: RANK[item['status']]) if verdicts else items[0]
        print(f"{case:<5} {head['status']:<4} {head['detail']}")
        for item in items:
            if item is not head:
                print(f"       {item['status']:<4} {item['detail']}")
    failed = sorted({item['case'] for item in RESULTS if item['status'] == 'FAIL'}, key=lambda value: int(value.split('-')[1]))
    print('\n' + (f'有 FAIL 的用例：{"、".join(failed)}' if failed else '没有 FAIL'))


def main():
    parser = argparse.ArgumentParser(description='Somnia 云服务器只读巡检（测试文档 003 的只读用例）')
    parser.add_argument('--external-only', action='store_true', help='只做本机的外网探测，不登录服务器')
    parser.add_argument('--server-only', action='store_true', help='只做服务器上的只读命令')
    parser.add_argument('--dry-run', action='store_true', help="做 Y-6 续期演练（约 2 分钟，走 Let's Encrypt staging）")
    parser.add_argument('--json', action='store_true', help='以 JSON 输出全部结果')
    args = parser.parse_args()
    for stream in (sys.stdout, sys.stderr):
        if hasattr(stream, 'reconfigure'):
            stream.reconfigure(errors='replace')
    external_cert = None if args.server_only else run_external()
    if not args.external_only and remote_ready():
        compare_units(run_server(args.dry_run))
        server_cert = next((item['detail'] for item in RESULTS if item['case'] == 'Y-5' and item['status'] == 'INFO' and 'serial=' in item['detail']), '')
        compare_certificate(external_cert, server_cert)
        check_clock()
    if args.json:
        print(json.dumps({'host': HOST, 'results': RESULTS}, ensure_ascii=False, indent=2))
    else:
        report()
    return 1 if any(item['status'] == 'FAIL' for item in RESULTS) else 0


if __name__ == '__main__':
    sys.exit(main())
