"""Build the merchant APK using an existing signing key.

Requires ANDROID_SDK_ROOT (or ANDROID_HOME), a JDK on PATH and these environment
variables: SOMNIA_ANDROID_KEYSTORE, SOMNIA_ANDROID_KEY_ALIAS,
SOMNIA_ANDROID_KEYSTORE_PASSWORD. Optionally set SOMNIA_ANDROID_KEY_PASSWORD.
The keystore is never generated or copied by this script. Keep it backed up outside
this repository: changing keys prevents in-place Android updates.
"""
from __future__ import annotations

import os
from pathlib import Path
import shutil
import subprocess
import tempfile
import zipfile

HERE = Path(__file__).resolve().parent
APP = HERE / 'app'
BACKEND = HERE.parent


def main():
    sdk_value = os.environ.get('ANDROID_SDK_ROOT') or os.environ.get('ANDROID_HOME')
    if not sdk_value:
        raise SystemExit('Set ANDROID_SDK_ROOT or ANDROID_HOME')
    sdk = Path(sdk_value)
    tools = sdk / 'build-tools' / '34.0.0'
    android_jar = sdk / 'platforms' / 'android-34' / 'android.jar'
    for name in ('SOMNIA_ANDROID_KEYSTORE', 'SOMNIA_ANDROID_KEY_ALIAS', 'SOMNIA_ANDROID_KEYSTORE_PASSWORD'):
        if not os.environ.get(name):
            raise SystemExit('Set ' + name)
    keystore = Path(os.environ['SOMNIA_ANDROID_KEYSTORE'])
    if not keystore.is_file():
        raise SystemExit('Signing keystore not found')
    java, javac = shutil.which('java'), shutil.which('javac')
    if not java or not javac or not android_jar.is_file():
        raise SystemExit('JDK and Android 34 platform are required')
    suffix = '.exe' if os.name == 'nt' else ''
    env = os.environ.copy()
    env['SOMNIA_ANDROID_KEY_PASSWORD'] = env.get('SOMNIA_ANDROID_KEY_PASSWORD') or env['SOMNIA_ANDROID_KEYSTORE_PASSWORD']
    def run(*args):
        subprocess.run([str(arg) for arg in args], check=True, env=env)
    with tempfile.TemporaryDirectory(prefix='somnia-apk-build-') as directory:
        build = Path(directory)
        for name in ('gen', 'classes', 'dex'):
            (build / name).mkdir()
        run(tools / ('aapt2' + suffix), 'compile', '--dir', APP / 'res', '-o', build / 'res.zip')
        run(tools / ('aapt2' + suffix), 'link', '-o', build / 'base.apk', '-I', android_jar,
            '--manifest', APP / 'AndroidManifest.xml', '-R', build / 'res.zip', '--java', build / 'gen',
            '--min-sdk-version', '21', '--target-sdk-version', '34', '--auto-add-overlay')
        sources = list((APP / 'src').rglob('*.java')) + list((build / 'gen').rglob('*.java'))
        run(javac, '-encoding', 'UTF-8', '-source', '8', '-target', '8', '-bootclasspath', android_jar,
            '-d', build / 'classes', *sources)
        classes = list((build / 'classes').rglob('*.class'))
        run(java, '-cp', tools / 'lib' / 'd8.jar', 'com.android.tools.r8.D8', '--lib', android_jar,
            '--min-api', '21', '--output', build / 'dex', *classes)
        with zipfile.ZipFile(build / 'base.apk', 'a', zipfile.ZIP_DEFLATED) as apk:
            apk.write(build / 'dex' / 'classes.dex', 'classes.dex')
        run(tools / ('zipalign' + suffix), '-f', '4', build / 'base.apk', build / 'aligned.apk')
        signer = tools / 'lib' / 'apksigner.jar'
        run(java, '-jar', signer, 'sign', '--ks', keystore, '--ks-key-alias', env['SOMNIA_ANDROID_KEY_ALIAS'],
            '--ks-pass', 'env:SOMNIA_ANDROID_KEYSTORE_PASSWORD', '--key-pass', 'env:SOMNIA_ANDROID_KEY_PASSWORD',
            '--out', build / 'signed.apk', build / 'aligned.apk')
        run(java, '-jar', signer, 'verify', '--verbose', build / 'signed.apk')
        for target in (BACKEND / 'release' / 'SomniaStation-1.0.0.apk', BACKEND / 'static' / 'download' / 'SomniaStation-1.0.0.apk'):
            target.parent.mkdir(parents=True, exist_ok=True)
            shutil.copyfile(build / 'signed.apk', target)
            print('Built ' + str(target))


if __name__ == '__main__':
    main()
