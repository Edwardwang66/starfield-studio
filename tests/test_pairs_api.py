from fastapi.testclient import TestClient
from PIL import Image
from starfield.server import create_app

TOKEN = 'pair-folder-tests-long-private-token'
AUTH = {'Authorization':'Bearer '+TOKEN}


def test_folder_workbench_requires_auth_and_no_device_connection(tmp_path, monkeypatch):
    folder = tmp_path/'capture'; folder.mkdir()
    for name, make, model in [('p.jpg','Apple','iPhone'),('c.jpg','Canon','EOS R5 II')]:
        exif = Image.Exif(); exif[271]=make; exif[272]=model
        Image.new('RGB',(64,64),(25,30,35)).save(folder/name, exif=exif)
    def build(value, phone, canon, group_id, max_side):
        assert phone['name']=='p.jpg' and canon['name']=='c.jpg'
        assert group_id=='night1'
        return {'id':'pair_'+'a'*32, 'folder':str(folder), 'output_folder':str(folder/'training_pairs'/'pair_test')}
    monkeypatch.setattr('starfield.pairs.build_pair', build)
    with TestClient(create_app(tmp_path/'hub', TOKEN)) as c:
        assert c.post('/api/pairs/scan', json={'folder':str(folder)}).status_code == 401
        scan = c.post('/api/pairs/scan', headers=AUTH, json={'folder':str(folder)})
        assert scan.status_code == 200, scan.text
        files={f['name']:f for f in scan.json()['files']}
        request={'folder':str(folder), 'phone':files['p.jpg'], 'canon':files['c.jpg'], 'group_id':'night1', 'confirm_pair':True}
        assert c.post('/api/pairs/build', headers=AUTH, json={**request,'confirm_pair':False}).status_code == 422
        result=c.post('/api/pairs/build', headers=AUTH, json=request)
        assert result.status_code==200, result.text
        assert result.json()['id'].startswith('pair_')
        # Nothing was fed into either independent live reconstruction stream.
        assert c.get('/api/state',headers=AUTH).json()['total_frames']==0
        assert c.get('/api/pairs/file',params={'folder':str(folder),'pair_id':'../bad','name':'pair.json'},headers=AUTH).status_code==404


def test_pair_download_is_authenticated_and_confined(tmp_path):
    folder = tmp_path/'capture'; folder.mkdir()
    pair_id = 'pair_'+'b'*32
    pair = folder/'training_pairs'/pair_id; pair.mkdir(parents=True)
    (pair/'pair.json').write_text('{"id":"test"}')
    (pair/'private.txt').write_text('not an asset')
    with TestClient(create_app(tmp_path/'hub', TOKEN)) as c:
        params = {'folder':str(folder), 'pair_id':pair_id, 'name':'pair.json'}
        assert c.get('/api/pairs/file', params=params).status_code == 401
        response = c.get('/api/pairs/file', params=params, headers=AUTH)
        assert response.status_code == 200 and response.json() == {'id':'test'}
        for name in ('private.txt', '../pair.json', 'originals/canon.cr3'):
            assert c.get('/api/pairs/file', params={**params,'name':name}, headers=AUTH).status_code == 404


def test_concurrent_builds_are_rejected_and_failure_releases_lock(tmp_path, monkeypatch):
    from concurrent.futures import ThreadPoolExecutor
    from threading import Event
    entered, release = Event(), Event()
    def slow_build(*args):
        entered.set()
        assert release.wait(5)
        raise ValueError('Synthetic alignment failure')
    monkeypatch.setattr('starfield.pairs.build_pair', slow_build)
    request = {'folder':str(tmp_path), 'phone':{'name':'p.jpg','fingerprint':'1:1'},
               'canon':{'name':'c.jpg','fingerprint':'1:2'}, 'group_id':'test', 'confirm_pair':True}
    with TestClient(create_app(tmp_path/'hub', TOKEN)) as c, ThreadPoolExecutor() as pool:
        pending = pool.submit(c.post, '/api/pairs/build', headers=AUTH, json=request)
        try:
            assert entered.wait(5)
            assert c.post('/api/pairs/build', headers=AUTH, json=request).status_code == 409
        finally:
            release.set()
        assert pending.result(timeout=5).status_code == 422
        assert c.post('/api/pairs/build', headers=AUTH, json=request).status_code == 422
