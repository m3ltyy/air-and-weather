import pytest
from psycopg.rows import dict_row

from src.dashboard import api, positive_id, station, stations
from src.ingest import save_latest
from tests.test_ingest import LOCATION, START, db, reading, setup


def test_station_isolation_and_quality_flag(db):
    load = setup(db)
    save_latest(db, load, reading(-1), START, START)
    db.row_factory = dict_row
    result = station(db, LOCATION['id'], 0)
    assert result['points'][0]['value'] == -1
    assert result['points'][0]['dq_flag'] == 'negative'
    assert result['weather'] is None
    assert stations(db, 'ZZ')[0]['id'] == LOCATION['id']
    assert stations(db, "ZZ' OR 1=1 --") == []
    with pytest.raises(ValueError):
        station(db, LOCATION['id'], 0, 123)
    with pytest.raises(LookupError):
        station(db, 9223372036854775807, 0)


@pytest.mark.parametrize('query', ['id=-1', 'id=1&hours=999', 'id=1&id=2',
                                 'id=1&sensor=bad', 'id=1&sql=delete', ''])
def test_invalid_request_rejected_before_query(query):
    with pytest.raises(ValueError):
        api(None, '/api/station', query)


@pytest.mark.parametrize('value', ['0', '-1', '1.0', '１２', str(2**63)])
def test_id_boundary(value):
    with pytest.raises(ValueError):
        positive_id(value)
