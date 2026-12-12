import http.client
import json
import os
import tempfile
import uuid
import zipfile
from pathlib import Path
from urllib.parse import quote, urlsplit

from common import files, write_json

SERVICE = 'https://agent-office.msh.team/boxkeeper/agent.deploy.v1.DeploymentService/'


def request(url, method, body=None, headers=None):
    parsed = urlsplit(url)
    if parsed.scheme != 'https' or not parsed.hostname or parsed.username or parsed.password:
        raise ValueError('expected HTTPS endpoint')
    path = (parsed.path or '/') + ('?' + parsed.query if parsed.query else '')
    connection = http.client.HTTPSConnection(parsed.hostname, parsed.port, timeout=180)
    try:
        connection.request(method, path, body=body, headers=headers or {})
        response = connection.getresponse()
        if response.status not in ([200] if method == 'GET' else [200, 201, 204]):
            raise RuntimeError(f'{method} HTTP {response.status}')
        if method == 'POST':
            return json.loads(response.read())
        if method == 'GET' and not response.read(1):
            raise RuntimeError('empty response')
        return response.status
    except (OSError, http.client.HTTPException, ValueError) as exc:
        raise RuntimeError(f'{method} failed ({type(exc).__name__})') from None
    finally:
        connection.close()


def deploy_zip_agent_office(out, name, title, unity=False):
    site = out / 'site'
    token = os.environ['MOONGATE_ACCESS_TOKEN']
    headers = {'Content-Type': 'application/json', 'X-Moongate-Access-Token': token}

    def rpc(operation, payload):
        return request(SERVICE + operation, 'POST', json.dumps(payload).encode(), headers)

    if not (site / 'index.html').is_file():
        raise ValueError('site/index.html missing')
    with tempfile.TemporaryDirectory(dir=out) as scratch:
        package = Path(scratch) / 'site.zip'
        with zipfile.ZipFile(package, 'w', compression=zipfile.ZIP_DEFLATED) as archive:
            for path in files(site):
                archive.write(path, path.relative_to(site).as_posix())
        upload = rpc('PrepareCodeUpload', {})
        signed = dict(upload.get('uploadHeaders', {}))
        signed['Content-Length'] = str(package.stat().st_size)
        with package.open('rb') as stream:
            request(upload['uploadUrl'], 'PUT', stream, signed)
        request_id = str(uuid.uuid4())
        result = rpc(
            'Deploy',
            {
                'name': name,
                'description': title,
                'requestId': request_id,
                'zip': {'codeRef': upload['codeRef']},
            },
        )
    url = result['deployment']['url']
    parsed = urlsplit(url)
    if parsed.query or parsed.fragment or parsed.username or parsed.password or parsed.scheme != 'https':
        raise ValueError('unexpected deployment URL')
    receipt = {
        'url': url,
        'requestId': request_id,
        'verified': False,
        'checks': {},
        'network': '可能需要办公网或 VPN' if '.cn-beijing-vpc.' in parsed.netloc else '仅验证当前网络',
    }
    try:
        receipt['checks']['index'] = request(url, 'GET')
        if unity:
            wasm = next((file for file in (site / 'Build').glob('*.wasm*') if file.is_file()), None)
            if not wasm:
                raise ValueError('Unity wasm missing')
            receipt['checks']['wasm'] = request(url.rstrip('/') + '/Build/' + quote(wasm.name), 'GET')
        receipt['verified'] = True
    finally:
        write_json(out / 'deployment.json', receipt)
    print('LIVE:', url)
    return receipt
