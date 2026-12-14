"""Run an operator-supplied private task without publishing its output."""
import base64
import hashlib
import hmac
import json
import os
from pathlib import Path
import re
import subprocess
import sys
import tempfile
import time
import zlib


def unpack(program, settings, inputs):
    package = json.loads(program)
    config = json.loads(settings)
    arguments = json.loads(inputs or '{}')
    if package.get('version') != 1 or config.get('version') != 1:
        raise ValueError('version')
    compressed = base64.b64decode(package['source'], validate=True)
    decoder = zlib.decompressobj()
    source = decoder.decompress(compressed, 1_000_001)
    if len(source) > 1_000_000 or not decoder.eof or decoder.unused_data:
        raise ValueError('size')
    if not hmac.compare_digest(hashlib.sha256(source).hexdigest(), package['sha256']):
        raise ValueError('integrity')
    compile(source, 'private_task.py', 'exec')
    excluded = {'JOB_PROGRAM', 'JOB_SETTINGS', 'GH_TOKEN', 'GITHUB_TOKEN',
                'ACTIONS_ID_TOKEN_REQUEST_TOKEN', 'ACTIONS_ID_TOKEN_REQUEST_URL'}
    reserved = ('GITHUB_', 'ACTIONS_', 'RUNNER_', 'JOB_')
    environment = {k: v for k, v in os.environ.items()
                   if k not in excluded and not k.startswith(reserved)}
    for key, value in config['environment'].items():
        if (not re.fullmatch(r'[A-Z][A-Z0-9_]*', key) or not isinstance(value, str)
                or key.startswith(reserved) or key == 'GH_TOKEN'):
            raise ValueError('environment')
        environment[key] = value
    for public_name, rule in config.get('arguments', {}).items():
        key = rule.get('environment', '')
        if not re.fullmatch(r'[A-Z][A-Z0-9_]*', key) or key.startswith(reserved) or key == 'GH_TOKEN':
            raise ValueError('argument environment')
        value = arguments.get(public_name, '') or ''
        if not isinstance(value, str) or value and not re.fullmatch(rule['pattern'], value):
            raise ValueError('argument')
        environment[key] = value
    proof = config['success_prefix'].encode('utf-8')
    if not proof or len(proof) > 120:
        raise ValueError('proof')
    return source, environment, proof


def execute(source, environment, proof, attempts=3):
    deadline = time.monotonic() + 50 * 60
    with tempfile.TemporaryDirectory(prefix='private-task-') as directory:
        task = Path(directory) / 'private_task.py'
        task.write_bytes(source)
        for attempt in range(attempts):
            with tempfile.TemporaryFile() as private_output:
                result = subprocess.run(
                    [sys.executable, '-I', str(task)], cwd=directory, env=environment,
                    stdin=subprocess.DEVNULL, stdout=private_output,
                    stderr=private_output,
                    timeout=max(1, min(45 * 60, deadline - time.monotonic())),
                )
                private_output.seek(0)
                lines = list(private_output)
                verified = any(line.startswith(proof) for line in lines)
                if result.returncode == 0 and verified:
                    return True
                # Only fixed categories may leave the private capture.
                private_text = b''.join(lines)
                category = ('authentication' if b'session expired' in private_text or b'requires verification' in private_text else
                            'document-unavailable' if b'unavailable at' in private_text else
                            'target-occupied' if b'append cells are no longer empty' in private_text else
                            'document-dialog' if b'Workbook dialog:' in private_text or b'Workbook copy dialog:' in private_text else
                            'clipboard' if b'did not return the selected cells' in private_text else
                            'dependency' if b'ModuleNotFoundError' in private_text else
                            'browser-timeout' if b'TimeoutError' in private_text else
                            'browser-launch' if b'Executable doesn\'t exist' in private_text else
                            'validation' if b'RuntimeError' in private_text else 'unknown')
                print('Task diagnostic: ' + category, flush=True)
                locations = re.findall(rb'(?:PRIVATE_TASK_LOCATION=|private_task\.py", line )(\d{1,6})', private_text)
                if locations:
                    print('Task diagnostic locations: ' + ','.join(item.decode('ascii') for item in locations[-12:]), flush=True)
            if attempt + 1 < attempts and time.monotonic() + 30 < deadline:
                time.sleep(30)
    return False


def main():
    try:
        source, environment, proof = unpack(
            os.environ.get('JOB_PROGRAM', ''), os.environ.get('JOB_SETTINGS', ''),
            os.environ.get('TASK_INPUTS', '{}'),
        )
        success = execute(source, environment, proof)
    except BaseException:
        success = False
    # No exception, configuration, child output, URLs, or files are published.
    print('Task completed and verified.' if success else 'Task requires attention.')
    return 0 if success else 1


if __name__ == '__main__':
    raise SystemExit(main())