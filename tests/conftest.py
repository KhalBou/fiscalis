import pytest

from db.session import create_all, current_user, make_engine, make_session_factory


@pytest.fixture()
def session():
    engine = make_engine("sqlite:///:memory:")
    create_all(engine)
    factory = make_session_factory(engine)
    token = current_user.set("Me Test")
    with factory() as s:
        yield s
    current_user.reset(token)
