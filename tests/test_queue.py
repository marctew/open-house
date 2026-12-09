from openhouse.sources.library import Queue


def items(n):
    return [{"id": i, "title": f"t{i}"} for i in range(n)]


def test_advance_and_end():
    q = Queue(items(3))
    assert q.current()["id"] == 0
    assert q.advance()["id"] == 1
    assert q.advance()["id"] == 2
    assert q.advance() is None


def test_repeat_all_and_one():
    q = Queue(items(2))
    q.repeat = "all"
    q.advance()
    assert q.advance()["id"] == 0
    q.repeat = "one"
    assert q.advance()["id"] == 0
    assert q.skip()["id"] == 1          # a user skip ignores repeat-one


def test_add_next_and_add():
    q = Queue(items(3))
    q.add([{"id": 10}], next_up=True)
    q.add([{"id": 11}])
    assert [t["id"] for t in q.as_list()] == [0, 10, 1, 2, 11]


def test_add_after_end_resumes():
    q = Queue(items(1))
    assert q.advance() is None
    q.add([{"id": 5}])
    assert q.current()["id"] == 5


def test_back_and_jump_bump_version():
    q = Queue(items(4))
    v = q.version
    q.jump(2)
    assert q.current()["id"] == 2 and q.version > v
    q.back()
    assert q.current()["id"] == 1


def test_shuffle_keeps_current_first():
    q = Queue(items(20))
    q.jump(5)
    q.set_shuffle(True)
    assert q.current()["id"] == 5 and q.pos == 0
    assert sorted(t["id"] for t in q.as_list()) == list(range(20))
    q.set_shuffle(False)
    assert q.current()["id"] == 5 and q.pos == 5


def test_remove_before_current_shifts():
    q = Queue(items(4))
    q.jump(2)
    q.remove(0)
    assert q.current()["id"] == 2 and q.pos == 1
    q.remove(1)            # can't remove the playing track
    assert q.current()["id"] == 2
