"""Reviewed manual selection from Academy Health's consultations section."""
def review(batch):
    if batch['scope'] not in ('consultations-selected-v1', 'catalogue-except-consultations-v1') or batch['complete']:
        raise ValueError('Only partial selections are supported')
    if batch['scope'] == 'consultations-selected-v1' and any(row['category'] != 'Консультации' for row in batch['rows']):
        raise ValueError('Unexpected Academy category')
    return batch
