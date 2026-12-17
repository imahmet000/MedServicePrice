import copy
import json
import unittest
from pathlib import Path
from unittest.mock import patch
from urllib.error import HTTPError
from parsers.refresh_sources import load_sources
from parsers.validation import validate_batch, amount
from parsers.adapters import ADAPTERS
from parsers.access import Fetcher, AccessDenied

ROOT = Path(__file__).resolve().parents[1]

class ValidationTest(unittest.TestCase):
    def setUp(self):
        self.sources={s['key']:s for s in load_sources()}
        self.batch=json.loads((ROOT/'data/reviewed/epifanov.json').read_text())
        self.source=self.sources[self.batch['source_key']]
    def test_real_reviewed_batches(self):
        for path in (ROOT/'data/reviewed').glob('*.json'):
            batch=json.loads(path.read_text()); source=self.sources[batch['source_key']]
            ADAPTERS[source['adapter']].review(validate_batch(batch,source))
    def test_duplicate_and_bad_values_are_rejected(self):
        for mutate in (lambda b: b['rows'].append(copy.deepcopy(b['rows'][0])),
                       lambda b: b['rows'][0].update(price=-1),
                       lambda b: b['rows'][0].update(price='30000'),
                       lambda b: b.update(source_url='https://other.example/'),
                       lambda b: b.update(rows=[])):
            b=copy.deepcopy(self.batch); mutate(b)
            with self.assertRaises(ValueError): validate_batch(b,self.source)
    def test_ambiguous_currency_is_rejected(self):
        self.assertEqual(amount('8 500 ₸'),8500)
        for s in ('8 500 / 11 050','от 5000','5000–7000','1.5'):
            with self.assertRaises(ValueError): amount(s)
    def test_permission_closed(self):
        with self.assertRaises(AccessDenied): Fetcher().price_page(self.source)
    def test_missing_page_or_structure_is_an_error(self):
        with self.assertRaises(ValueError): ADAPTERS['epifanov_v1'].parse_html('<html>not found</html>')
        f=Fetcher(); f.get=lambda *_: (_ for _ in ()).throw(HTTPError('https://example.org',404,'not found',{},None))
        source=copy.deepcopy(self.source); source['mode']='automatic'; source['policy'].update(decision='allowed',basis='reviewed',terms_sha256='0',terms_url=source['url'])
        # Policy is also time bounded; 404 must never be treated as an empty price list.
        source['policy']['reviewed_at']=__import__('datetime').datetime.now(__import__('datetime').timezone.utc).isoformat()
        with self.assertRaises(HTTPError): f.price_page(source)

if __name__=='__main__': unittest.main()
