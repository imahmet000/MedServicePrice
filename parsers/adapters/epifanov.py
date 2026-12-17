"""Epifanov: reviewed extracts and the consultations table, not the whole site."""
from bs4 import BeautifulSoup
from parsers.validation import amount, normalized


def review(batch):
    if any(r['category'] != 'Консультации' for r in batch['rows']):
        raise ValueError('Epifanov v1 supports consultations only')
    return batch


def parse_html(html):
    soup = BeautifulSoup(html, 'html.parser')
    section = soup.select_one('#vb-q9t-consultations')
    if section is None or 'Консультации врачей' not in section.get_text():
        raise ValueError('Epifanov consultations section changed')
    table = section.find('table')
    if table is None:
        raise ValueError('Missing consultations table')
    headers = [normalized(x.get_text(' ', strip=True)) for x in table.select('th')]
    if headers != ['Наименование услуги', 'Цена, ₸']:
        raise ValueError('Epifanov table headers changed')
    rows = []
    for tr in table.select('tbody tr'):
        cells = tr.find_all('td', recursive=False)
        if len(cells) != 2:
            raise ValueError('Epifanov row structure changed')
        name, raw = [normalized(c.get_text(' ', strip=True)) for c in cells]
        rows.append({'key': name.casefold(), 'name': name, 'price': amount(raw),
                     'kind': 'exact', 'category': 'Консультации', 'note': '',
                     'evidence': name + ' | ' + raw})
    if not rows:
        raise ValueError('Empty Epifanov table')
    return rows
