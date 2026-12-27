import pytest
from streamlit.testing.v1 import AppTest
from ui import backend


@pytest.fixture(scope="module")
def sample():
    return backend.load(backend.DEMO)


def test_backend_contract(sample):
    d = sample.snapshot()
    assert (len(d["operations"]), len(d["accounts"]), len(d["cases"])) == (1000, 205, 27)
    assert d["total"] == "52 570 190 ₸"
    by_id = {row["id"]: row for row in d["operations"]}
    assert (by_id["T000277"]["score"], by_id["T000743"]["score"]) == (45, 100)
    assert by_id["T000277"]["level"] == "средний"
    assert [c["score"] for c in d["cases"]] == sorted([c["score"] for c in d["cases"]], reverse=True)
    assert [c for c in d["cases"] if "T000743" in [t["id"] for t in c["rows"]]][0]["values"] == [
        476000, 464900, 444100, 426000, 405600]
    assert [c["roles"]["ACC0188"] for c in sorted(d["cases"], key=lambda c: c["start"])
            if c["id"] in d["linkers"]["ACC0188"]] == ["получатель", "отправитель", "участник круга"]


@pytest.mark.parametrize("raw", [b"", b"junk", b"1,2\n1,3", b"\x00\x00\x00"])
def test_bad_csv(raw):
    with pytest.raises(ValueError, match="[а-яА-Я]"):
        backend.load(raw)


def test_app():
    app = AppTest.from_file("app.py", default_timeout=45).run()
    assert not app.exception
    app.button[0].click().run()
    assert not app.exception
    assert app.session_state.dataset.summary["transactions"] == 1000
    for key in ["risks", "case", "quality", "data"]:
        app.radio[0].set_value(key).run()
        assert not app.exception
