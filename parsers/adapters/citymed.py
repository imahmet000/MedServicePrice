"""CITYMED reviewed extracts. Automatic HTML parsing is deliberately unsupported.

The page uses positional Tilda cards, with time-dependent MRI tariffs and conflicting
contact addresses in its privacy policy. Do not guess associations from all digits.
"""


def review(batch):
    for row in batch['rows']:
        if 'МРТ' in row['name'] and not row.get('note'):
            raise ValueError('CITYMED MRI requires its published time/area conditions')
    return batch
