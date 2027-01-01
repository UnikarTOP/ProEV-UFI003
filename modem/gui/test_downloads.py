import io, hashlib, tempfile
from pathlib import Path
from unittest.mock import patch
import downloads as d

for url in ['http://github.com/x','https://github.com.attacker.invalid','https://github.com@evil.org']:
    try: d.validate(url)
    except RuntimeError: pass
    else: raise AssertionError(url)

class Response(io.BytesIO):
    def geturl(self): return 'https://github.com/file'

with tempfile.TemporaryDirectory() as tmp, patch('downloads.build_opener') as op, patch('downloads.time.sleep'):
    cache=Path(tmp)
    item=('a','test','https://github.com/file',hashlib.sha256(b'abc').hexdigest(),3)
    def fetch():return d.get(item,cache,lambda *a: None)
    request=op.return_value.open
    for data in [b'abd',b'abcd']:
        request.return_value=Response(data)
        try:fetch()
        except RuntimeError:pass
        else:raise AssertionError()
        assert not list(cache.iterdir())
    request.side_effect=[OSError(),Response(b'a'),Response(b'abc')]
    target=fetch()
    assert fetch().read_bytes()==b'abc'
    target.write_bytes(b'bad')
    request.side_effect=[Response(b'abc')]
    assert fetch().read_bytes()==b'abc'
print('PASS: redirect, integrity, length, retry, cache recovery')
