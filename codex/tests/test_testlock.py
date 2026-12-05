"""test_testlock.py — testlock.py(/aml:test 의 잠금 계산) 검사 (표준 라이브러리만).

사용법 (저장소 루트에서): python3 <판>/tests/test_testlock.py
임시 git 저장소를 만들어 상태 판단 · 잠금 · 비교 · 승인 이력 · 망가뜨려 보기 되돌리기 ·
잠금 해제를 실제로 돌려 본다. 세 판(claude-code·codex·copilot)의 이 파일은 같은 내용이다.
"""
import json
import os
import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

sys.dont_write_bytecode = True
HERE = Path(__file__).resolve().parent
SCRIPT = HERE.parent / "aml" / "scripts" / "testlock.py"
REPO = HERE.parent.parent

TASKS = """# 할 일 — 계산기

## 1. 더하기와 빼기

- [ ] 1.1 더하기
- [ ] 1.2 빼기
- [ ] 1.3 화면 색 바꾸기
"""


class Project:
    """임시 aml 프로젝트 하나 (git 저장소 + spec.md · task.md)."""

    def __init__(self, git=True):
        self.dir = Path(tempfile.mkdtemp(prefix="testlock-"))
        self.home = Path(tempfile.mkdtemp(prefix="testlock-home-"))
        self.env = dict(os.environ)
        self.env.update({
            "HOME": str(self.home), "GIT_CONFIG_NOSYSTEM": "1",
            "GIT_AUTHOR_NAME": "t", "GIT_AUTHOR_EMAIL": "t@example.com",
            "GIT_COMMITTER_NAME": "t", "GIT_COMMITTER_EMAIL": "t@example.com",
            "PYTHONDONTWRITEBYTECODE": "1", "PYTHONIOENCODING": "utf-8",
        })
        self.env.pop("GIT_CONFIG_GLOBAL", None)
        self.write("spec.md", "# 계산기\n")
        self.write("task.md", TASKS)
        self.write("progress.md", "# 진행 기록\n")
        self.write("src/calc.py", "def add(a, b):\n    raise NotImplementedError\n")
        if git:
            self.git("init", "-q")
            self.git("add", "-A")
            self.git("commit", "-q", "-m", "plan")

    def close(self):
        shutil.rmtree(self.dir, ignore_errors=True)
        shutil.rmtree(self.home, ignore_errors=True)

    def path(self, rel):
        return self.dir / rel

    def write(self, rel, text):
        p = self.path(rel)
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_text(text, encoding="utf-8")

    def read(self, rel):
        return self.path(rel).read_text(encoding="utf-8")

    def git(self, *args):
        r = subprocess.run(["git", *args], cwd=self.dir, env=self.env,
                           capture_output=True, text=True, encoding="utf-8")
        if r.returncode != 0:
            raise AssertionError("git %s 실패: %s" % (" ".join(args), r.stderr))
        return r.stdout

    def tl(self, *args):
        r = subprocess.run([sys.executable, str(SCRIPT), *args], cwd=self.dir, env=self.env,
                           capture_output=True, text=True, encoding="utf-8")
        return r.returncode, r.stdout + r.stderr

    def head_subject(self):
        return self.git("log", "-1", "--format=%s").strip()

    def head_files(self):
        out = self.git("-c", "core.quotepath=false", "show", "--name-only", "--format=", "HEAD")
        return set(out.split())

    def check_task(self, tid):
        text = self.read("task.md").replace("- [ ] %s " % tid, "- [x] %s " % tid)
        self.write("task.md", text)
        self.git("commit", "-q", "-am", "feat: %s" % tid)

    def lock(self, extra=()):
        """먼저 쓰기의 정상 경로: start → 테스트 작성 → lock."""
        code, out = self.tl("start")
        assert code == 0, out
        self.write("tests/test_calc.py", "def test_add():\n    assert add(2, 3) == 5\n")
        self.write("tests/test_sub.py", "def test_sub():\n    assert sub(5, 3) == 2\n")
        self.write("pytest.ini", "[pytest]\n")
        self.write("src/calc.py", "def add(a, b):\n    raise NotImplementedError\n\n"
                                  "def sub(a, b):\n    raise NotImplementedError\n")
        args = ["lock", "--feature", "계산기", "--task", "1.1", "--task", "1.2",
                "--test", "1.1=tests/test_calc.py::test_add",
                "--test", "1.2=tests/test_sub.py::test_sub",
                "--command", "python3 -m pytest -q",
                "--file", "tests/test_calc.py", "--file", "tests/test_sub.py",
                "--file", "pytest.ini", "--also", "src/calc.py", *extra]
        return self.tl(*args)


class TestLockFlow(unittest.TestCase):
    def setUp(self):
        self.p = Project()

    def tearDown(self):
        self.p.close()

    # ── 상태 ──────────────────────────────────────────────────────────────

    def test_status_new_then_none(self):
        code, out = self.p.tl("status")
        self.assertEqual(code, 0, out)
        self.assertTrue(out.startswith("상태: 새로 시작"), out)
        for tid in ("1.1", "1.2", "1.3"):
            self.p.check_task(tid)
        code, out = self.p.tl("status")
        self.assertTrue(out.startswith("상태: 대상 없음"), out)

    def test_status_lists_uncommitted_changes(self):
        self.p.write("notes.txt", "사용자 메모\n")
        code, out = self.p.tl("status")
        self.assertIn("notes.txt", out)

    # ── 잠금 ──────────────────────────────────────────────────────────────

    def test_lock_commits_only_listed_files(self):
        self.p.write("draft.txt", "커밋하면 안 되는 사용자 파일\n")
        code, out = self.p.lock()
        self.assertEqual(code, 0, out)
        self.assertEqual(self.p.head_subject(), "test: 잠금 — 계산기")
        files = self.p.head_files()
        self.assertEqual(files, {"tests/test_calc.py", "tests/test_sub.py", "pytest.ini",
                                 "src/calc.py", ".aml/LOCKED"})
        self.assertTrue(self.p.path("draft.txt").exists())
        lock = json.loads(self.p.read(".aml/LOCKED"))
        self.assertEqual(sorted(lock["files"]), ["pytest.ini", "tests/test_calc.py", "tests/test_sub.py"])
        self.assertNotIn("src/calc.py", lock["files"])   # 빈 함수는 커밋만, 지키지 않는다
        code, out = self.p.tl("status")
        self.assertTrue(out.startswith("상태: go 진행 중"), out)
        self.assertIn("1.1", out)
        self.assertIn("1.2", out)

    def test_lock_refuses_without_git(self):
        q = Project(git=False)
        try:
            code, out = q.tl("start")
            self.assertEqual(code, 1, out)
            self.assertIn("git", out)
        finally:
            q.close()

    def test_lock_refuses_file_dirty_at_start(self):
        self.p.write("src/calc.py", "# 사용자가 쓰다 만 코드\n")
        code, out = self.p.lock()
        self.assertEqual(code, 1, out)
        self.assertIn("src/calc.py", out)
        self.assertFalse(self.p.path(".aml/LOCKED").exists())

    def test_lock_refuses_other_staged_file(self):
        self.p.write("other.txt", "x\n")
        self.p.git("add", "other.txt")
        code, out = self.p.lock()
        self.assertEqual(code, 1, out)
        self.assertIn("other.txt", out)
        self.assertFalse(self.p.path(".aml/LOCKED").exists())

    def test_lock_refuses_unknown_or_done_task(self):
        self.p.check_task("1.1")
        code, out = self.p.lock()
        self.assertEqual(code, 1, out)
        self.assertIn("1.1", out)

    def test_lock_refuses_second_round(self):
        self.assertEqual(self.p.lock()[0], 0)
        code, out = self.p.tl("start")
        self.assertEqual(code, 1, out)

    # ── 비교 ──────────────────────────────────────────────────────────────

    def test_check_lists_tests_for_current_task(self):
        self.p.lock()
        code, out = self.p.tl("check", "--task", "1.1")
        self.assertEqual(code, 0, out)
        must, may = out.split("아직 실패해도 되는 테스트:")
        self.assertIn("tests/test_calc.py::test_add", must)
        self.assertNotIn("tests/test_sub.py::test_sub", must)
        self.assertIn("tests/test_sub.py::test_sub", may)
        self.p.check_task("1.1")
        code, out = self.p.tl("check", "--task", "1.2")
        must, may = out.split("아직 실패해도 되는 테스트:")
        self.assertIn("tests/test_calc.py::test_add", must)
        self.assertIn("tests/test_sub.py::test_sub", must)

    def test_check_catches_shell_edit_and_delete(self):
        self.p.lock()
        self.p.write("tests/test_calc.py", "def test_add():\n    assert True\n")
        code, out = self.p.tl("check")
        self.assertEqual(code, 1, out)
        self.assertIn("수정: tests/test_calc.py", out)
        self.p.path("tests/test_sub.py").unlink()
        code, out = self.p.tl("check")
        self.assertIn("삭제: tests/test_sub.py", out)

    def test_check_catches_staged_change(self):
        self.p.lock()
        self.p.write("pytest.ini", "[pytest]\naddopts = -k 'not add'\n")
        self.p.git("add", "pytest.ini")
        code, out = self.p.tl("check")
        self.assertEqual(code, 1, out)
        self.assertIn("수정: pytest.ini (작업 파일, 스테이징)", out)

    def test_new_test_file_is_listed_not_blocked(self):
        self.p.lock()
        self.p.write("tests/test_bug_12.py", "def test_bug():\n    assert add(0, 0) == 0\n")
        code, out = self.p.tl("check")
        self.assertEqual(code, 0, out)
        self.assertIn("새 테스트 파일: tests/test_bug_12.py", out)

    # ── 승인 이력 ─────────────────────────────────────────────────────────

    def test_open_close_with_approval_record(self):
        self.p.lock()
        code, out = self.p.tl("open", "--file", "tests/test_calc.py", "--reason", "3+4 는 7 이다")
        self.assertEqual(code, 0, out)
        self.p.write("tests/test_calc.py", "def test_add():\n    assert add(3, 4) == 7\n")
        code, out = self.p.tl("close", "--file", "tests/test_calc.py")
        self.assertEqual(code, 0, out)
        self.assertEqual(self.p.head_subject(), "test: 기대값 변경 — 3+4 는 7 이다")
        self.assertEqual(self.p.head_files(), {"tests/test_calc.py", ".aml/LOCKED"})
        self.assertEqual(self.p.tl("check")[0], 0)
        code, out = self.p.tl("report")             # progress.md 에 승인 기록이 아직 없다
        self.assertEqual(code, 1, out)
        self.assertIn("승인 확인 불가: 1", out)
        self.p.write("progress.md", "# 진행 기록\n\n- 승인: 3+4 는 7 이다 (사용자)\n")
        code, out = self.p.tl("report")
        self.assertEqual(code, 0, out)
        self.assertIn("승인 기록 있음: 1", out)

    def test_reason_must_appear_as_approval_line(self):
        self.p.lock()
        self.p.tl("open", "--file", "tests/test_calc.py", "--reason", "수정")
        self.p.write("tests/test_calc.py", "def test_add():\n    assert add(1, 1) == 2\n")
        self.p.tl("close", "--file", "tests/test_calc.py")
        self.p.write("progress.md", "# 진행 기록\n\n- 한 일: 화면 수정\n")   # '수정' 이 우연히 들어 있을 뿐
        code, out = self.p.tl("report")
        self.assertEqual(code, 1, out)
        self.p.write("progress.md", "# 진행 기록\n\n- 승인: 수정 (사용자)\n")
        self.assertEqual(self.p.tl("report")[0], 0)

    def test_report_flags_commit_outside_lock(self):
        self.p.lock()
        self.p.write("tests/test_calc.py", "def test_add():\n    assert True\n")
        self.p.git("commit", "-q", "-am", "feat: 1.1 더하기")
        code, out = self.p.tl("report")
        self.assertEqual(code, 1, out)
        self.assertIn("잠금 밖 커밋", out)
        self.assertIn("지문이 다름: 1", out)

    def test_report_flags_forged_fingerprint(self):
        self.p.lock()
        self.p.write("tests/test_calc.py", "def test_add():\n    assert True\n")
        lock = json.loads(self.p.read(".aml/LOCKED"))
        lock["files"]["tests/test_calc.py"] = self.p.git("hash-object", "tests/test_calc.py").strip()
        self.p.write(".aml/LOCKED", json.dumps(lock))
        self.assertEqual(self.p.tl("check")[0], 1)   # 스테이징·커밋과 달라 check 가 잡는다
        self.p.git("commit", "-q", "-am", "지문까지 바꿔 커밋")
        self.assertEqual(self.p.tl("check")[0], 0)   # 커밋까지 하면 check 는 속는다 — report 가 잡아야 한다
        code, out = self.p.tl("report")
        self.assertEqual(code, 1, out)
        self.assertIn("이력 없이", out)

    # ── 망가뜨려 보기 ─────────────────────────────────────────────────────

    def test_mutate_restores_exact_bytes_and_survives_interrupt(self):
        self.p.lock()
        original = "def add(a, b):\n    return a + b\n"
        self.p.write("src/calc.py", original)   # 커밋하지 않은 편집이 있어도 그대로 돌아와야 한다
        code, out = self.p.tl("mutate-start", "--file", "src/calc.py")
        self.assertEqual(code, 0, out)
        self.p.write("src/calc.py", "def add(a, b):\n    return a - b\n")
        code, out = self.p.tl("status")          # 여기서 끊겼다고 치자
        self.assertTrue(out.startswith("상태: 되돌리기 남음"), out)
        code, out = self.p.tl("mutate-end")
        self.assertEqual(code, 0, out)
        self.assertEqual(self.p.read("src/calc.py"), original)
        self.assertTrue(self.p.tl("status")[1].startswith("상태: go 진행 중"))

    def test_mutate_refuses_locked_test_and_double_start(self):
        self.p.lock()
        code, out = self.p.tl("mutate-start", "--file", "tests/test_calc.py")
        self.assertEqual(code, 1, out)
        self.assertEqual(self.p.tl("mutate-start", "--file", "src/calc.py")[0], 0)
        code, out = self.p.tl("mutate-start", "--file", "src/calc.py")
        self.assertEqual(code, 1, out)
        self.p.tl("mutate-end")

    # ── 확인 필요 ─────────────────────────────────────────────────────────

    def test_broken_or_missing_lock_needs_check(self):
        self.p.lock()
        self.p.write(".aml/LOCKED", "{깨진 JSON")
        code, out = self.p.tl("status")
        self.assertTrue(out.startswith("상태: 확인 필요"), out)
        self.p.path(".aml/LOCKED").unlink()
        code, out = self.p.tl("status")
        self.assertTrue(out.startswith("상태: 확인 필요"), out)
        self.assertIn("사라졌", out)

    # ── 잠금 해제와 다음 회차 ─────────────────────────────────────────────

    def test_unlock_refuses_while_targets_remain(self):
        self.p.lock()
        code, out = self.p.tl("unlock")
        self.assertEqual(code, 1, out)
        self.assertIn("1.1", out)

    def test_unlock_refuses_report_problem_unless_accepted(self):
        self.p.lock()
        self.p.check_task("1.1")
        self.p.check_task("1.2")
        self.p.write("tests/test_calc.py", "def test_add():\n    assert True\n")
        self.p.git("commit", "-q", "-am", "몰래 바꿈")
        self.assertEqual(self.p.tl("unlock")[0], 1)
        code, out = self.p.tl("unlock", "--accept", "사용자가 확인하고 받아들임")
        self.assertEqual(code, 0, out)
        self.assertIn("사용자가 확인하고 받아들임", self.p.git("log", "-1", "--format=%B"))

    def test_full_round_then_next_round(self):
        self.p.lock()
        self.p.check_task("1.1")
        self.assertTrue(self.p.tl("status")[1].startswith("상태: go 진행 중"))
        self.p.check_task("1.2")
        code, out = self.p.tl("status")          # 1.3(화면 색)은 대상이 아니어도 남아 있다
        self.assertTrue(out.startswith("상태: 마무리 가능"), out)
        code, out = self.p.tl("unlock")
        self.assertEqual(code, 0, out)
        self.assertEqual(self.p.head_subject(), "test: 잠금 해제 — 계산기")
        self.assertFalse(self.p.path(".aml/LOCKED").exists())
        self.assertTrue(self.p.path("tests/test_calc.py").exists())   # 테스트는 남는다
        code, out = self.p.tl("status")
        self.assertTrue(out.startswith("상태: 새로 시작"), out)        # 1.3 이 남아 있다
        self.assertIn("지난 회차", out)
        self.p.check_task("1.3")
        self.assertTrue(self.p.tl("status")[1].startswith("상태: 대상 없음"))
        self.p.write("task.md", self.p.read("task.md") + "- [ ] 2.1 곱하기\n")
        self.assertTrue(self.p.tl("status")[1].startswith("상태: 새로 시작"))

    # ── 경로 ──────────────────────────────────────────────────────────────

    def test_paths_with_backslash_korean_and_space(self):
        self.p.tl("start")
        self.p.write("tests/한글 테스트.py", "def test_x():\n    assert 1 + 1 == 2\n")
        absolute = str(self.p.path("tests/한글 테스트.py"))
        code, out = self.p.tl("lock", "--feature", "계산기", "--task", "1.1",
                              "--test", "1.1=tests/한글 테스트.py::test_x",
                              "--command", "pytest", "--file", "tests\\한글 테스트.py")
        self.assertEqual(code, 0, out)
        lock = json.loads(self.p.read(".aml/LOCKED"))
        self.assertEqual(list(lock["files"]), ["tests/한글 테스트.py"])
        code, out = self.p.tl("open", "--file", absolute, "--reason", "경로 확인")
        self.assertEqual(code, 0, out)


    def test_crlf_setting_does_not_look_like_a_change(self):
        self.p.git("config", "core.autocrlf", "true")
        self.p.tl("start")
        self.p.path("tests").mkdir()
        self.p.path("tests/test_crlf.py").write_bytes(b"def test_x():\r\n    assert 1 == 1\r\n")
        code, out = self.p.tl("lock", "--feature", "줄바꿈", "--task", "1.1", "--test", "1.1=t",
                              "--command", "pytest", "--file", "tests/test_crlf.py")
        self.assertEqual(code, 0, out)
        code, out = self.p.tl("check")
        self.assertEqual(code, 0, out)


class TestSubfolderProject(unittest.TestCase):
    """aml 프로젝트가 더 큰 git 저장소의 하위 폴더일 때 (/aml:new 는 이미 저장소 안이면 새로 만들지 않는다)."""

    def setUp(self):
        self.outer = Project()                      # 바깥 저장소
        sub = self.outer.dir / "apps" / "cart"
        sub.mkdir(parents=True)
        for name in ("spec.md", "task.md", "progress.md"):
            shutil.move(str(self.outer.dir / name), str(sub / name))
        shutil.move(str(self.outer.dir / "src"), str(sub / "src"))
        self.outer.git("add", "-A")
        self.outer.git("commit", "-q", "-m", "move into subfolder")
        self.p = Project.__new__(Project)           # 같은 git·환경, 루트만 하위 폴더
        self.p.dir, self.p.home, self.p.env = sub, self.outer.home, self.outer.env

    def tearDown(self):
        self.outer.close()

    def test_full_round_in_subfolder(self):
        self.p.write("notes.txt", "사용자 메모\n")
        code, out = self.p.lock()
        self.assertEqual(code, 0, out)
        self.assertEqual(self.p.head_files(), {"apps/cart/tests/test_calc.py", "apps/cart/tests/test_sub.py",
                                               "apps/cart/pytest.ini", "apps/cart/src/calc.py",
                                               "apps/cart/.aml/LOCKED"})
        self.assertTrue(self.p.tl("status")[1].startswith("상태: go 진행 중"))
        self.assertEqual(self.p.tl("check")[0], 0)
        self.p.write("tests/test_bug.py", "def test_b():\n    assert True\n")
        self.assertIn("새 테스트 파일: tests/test_bug.py", self.p.tl("check")[1])
        self.p.write("tests/test_calc.py", "def test_add():\n    assert True\n")
        code, out = self.p.tl("check")
        self.assertEqual(code, 1, out)
        self.assertIn("수정: tests/test_calc.py", out)
        self.p.git("checkout", "--", "tests/test_calc.py")
        self.assertEqual(self.p.tl("report")[0], 0)
        self.p.check_task("1.1")
        self.p.check_task("1.2")
        code, out = self.p.tl("unlock")
        self.assertEqual(code, 0, out)
        self.assertTrue(self.p.tl("status")[1].startswith("상태: 새로 시작"))

    def test_dirty_file_at_start_is_refused_in_subfolder(self):
        self.p.write("src/calc.py", "# 사용자가 쓰다 만 코드\n")
        code, out = self.p.lock()
        self.assertEqual(code, 1, out)
        self.assertIn("src/calc.py", out)


class TestMutatePath(unittest.TestCase):
    def test_mutate_end_refuses_record_outside_project(self):
        p = Project()
        try:
            p.write("src/calc.py", "x = 1\n")
            self.assertEqual(p.tl("mutate-start", "--file", "src/calc.py")[0], 0)
            rec = json.loads(p.read(".aml/mutate/record.json"))
            outside = "outside-%s.py" % p.dir.name      # 다른 실행의 흔적과 겹치지 않는 이름
            rec["file"] = "../" + outside
            p.write(".aml/mutate/record.json", json.dumps(rec))
            code, out = p.tl("mutate-end")
            self.assertEqual(code, 1, out)
            self.assertFalse((p.dir.parent / outside).exists())
        finally:
            p.close()


class TestCopies(unittest.TestCase):
    def test_three_copies_are_identical(self):
        copies = [REPO / d / "aml" / "scripts" / "testlock.py" for d in ("claude-code", "codex", "copilot")]
        present = [c for c in copies if c.exists()]
        if len(present) < 2:
            self.skipTest("다른 판 사본이 없음 (단독 설치본)")
        first = present[0].read_bytes()
        for c in present[1:]:
            self.assertEqual(c.read_bytes(), first, "%s 이(가) %s 와 다릅니다" % (c, present[0]))


if __name__ == "__main__":
    result = unittest.main(exit=False, verbosity=1).result
    if result.wasSuccessful():
        print("정상: testlock 검사 %d개 통과" % result.testsRun)
        sys.exit(0)
    sys.exit(1)
