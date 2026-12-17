"""One-time import of the official SEMA public price page."""

def review(batch):
    categories = {'Лабораторная диагностика', 'Радиологические услуги', 'Медицинские применения'}
    if batch['scope'] != 'public-pricelist-selected-v1' or batch['complete']:
        raise ValueError('Only partial one-time imports are supported')
    if any(row['category'] not in categories for row in batch['rows']):
        raise ValueError('Unexpected SEMA price section')
    return batch
