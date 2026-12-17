"""Explicit registry: never dynamically import a module named by input data."""
from . import epifanov, citymed, astanaclinic, academy, epifanov_procedures, sema

ADAPTERS = {'epifanov_v1': epifanov, 'citymed_v1': citymed, 'astanaclinic_v1': astanaclinic,
            'academy_manual_v1': academy, 'epifanov_procedures_manual_v1': epifanov_procedures,
            'sema_manual_v1': sema}
