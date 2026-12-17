"""Reviewed manual selection from Epifanov's non-consultation price tables."""
def review(batch):
    categories = {'Аппаратные процедуры', 'Лечебные процедуры', 'Реабилитация', 'Курсовое лечение', 'Инъекции и инфузии', 'Массаж'}
    if batch['scope'] != 'procedures-v1' or any(r['category'] not in categories for r in batch['rows']):
        raise ValueError('Unexpected procedure section')
    return batch
