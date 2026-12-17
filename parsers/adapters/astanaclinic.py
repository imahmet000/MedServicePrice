"""Astana GMB2 reviewed extracts: citizenship tariff must remain explicit."""


def review(batch):
    for row in batch['rows']:
        if 'граждан Республики Казахстан' not in row.get('note', ''):
            raise ValueError('GMB2 v1 requires the Kazakhstan citizen tariff note')
        if row['category'] != 'УЗИ':
            raise ValueError('GMB2 v1 scope is pediatric ultrasound only')
    return batch
