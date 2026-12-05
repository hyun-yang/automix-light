#!/usr/bin/env python3
"""testlock.py — /aml:test 의 잠금 계산 (표준 라이브러리만 사용).

/aml:test 와 /aml:go 가 정해진 계산을 지시문에 맡기지 않고 이 스크립트에 맡긴다.
프로젝트 루트(spec.md · task.md 가 있는 곳)에서 부른다.

  status                         지금 상태 하나를 알려 준다 (첫 줄: "상태: …")
  start                          먼저 쓰기 시작 — git 확인, 지금 커밋하지 않은 파일을 기억
  lock --feature F --task N … --test N=이름 … --command C --file P … [--also P …]
                                 테스트(--file, 지킴)와 빈 함수·계획 문서(--also, 커밋만)를
                                 .aml/LOCKED 와 함께 "test: 잠금 — F" 로 커밋
  check [--task N]               잠긴 파일이 바뀌었는지, 지금 통과해야 할 테스트는 무엇인지
  open --file P --reason R       사용자가 승인한 기대값 변경 한 건만 위해 잠시 엶
  close --file P                 다시 잠그고 "test: 기대값 변경 — R" 로 커밋
  mutate-start --file P          망가뜨려 보기 전에 원본을 보관
  mutate-end                     원본으로 되돌리고 지문이 같은지 확인
  report                         회차 시작부터의 변경을 승인 기록 있음 / 확인 불가 / 지문이 다름으로
  unlock [--accept 이유]         잠금을 풀고 "test: 잠금 해제 — F" 로 커밋

종료 코드: 0 = 정상, 1 = 거부했거나 문제를 찾음, 2 = 사용법 오류.
잠금은 "몰래 바꾸면 드러나게" 하는 장치다. 막지 못하는 길은 report 가 드러낸다.
"""
from __future__ import annotations

import argparse
import fnmatch
import hashlib
import json
import os
import re
import shutil
import subprocess
import sys
from datetime import datetime
from pathlib import Path

LOCK = ".aml/LOCKED"
START = ".aml/test-start.json"
MUT_DIR = ".aml/mutate"
MUT_REC = MUT_DIR + "/record.json"
MUT_COPY = MUT_DIR + "/original"

TASK_RE = re.compile(r"^\s*[-*]\s+\[( |x|X)\]\s+(\d+(?:\.\d+)*)(?=[\s:.)]|$)")

# 흔한 테스트 파일 위치·이름 (안전망의 FIXING 목록과 같다) — 새 테스트 파일을 알려 줄 때만 쓴다.
TEST_PATTERNS = (
    "*/tests/*", "*/test/*", "*/__tests__/*", "tests/*", "test/*", "__tests__/*",
    "*test_*.py", "*_test.py", "*_test.go", "*_test.rb", "*_spec.rb", "*_test.dart",
    "*.test.js", "*.test.jsx", "*.test.ts", "*.test.tsx",
    "*.spec.js", "*.spec.jsx", "*.spec.ts", "*.spec.tsx", "*.spec.dart", "*Test.java", "*Tests.cs",
)


class Refuse(Exception):
    """사용자에게 이유를 말하고 종료 코드 1 로 끝낸다."""


# ── 바탕 도구 ─────────────────────────────────────────────────────────────

def now():
    return datetime.now().astimezone().isoformat(timespec="seconds")


def sha_bytes(data):
    return hashlib.sha256(data).hexdigest()


def sha_file(path):
    try:
        return sha_bytes(Path(path).read_bytes())
    except (FileNotFoundError, IsADirectoryError, NotADirectoryError):
        return None


def _run(root, args):
    try:
        r = subprocess.run(["git", "-c", "core.quotepath=false", *args], cwd=root, capture_output=True)
    except FileNotFoundError:
        return 127, b"", "git 명령이 없습니다"
    return r.returncode, r.stdout, r.stderr.decode("utf-8", "replace")


def git(root, *args):
    code, out, err = _run(root, args)
    return code, out.decode("utf-8", "replace"), err


def git_bytes(root, *args):
    return _run(root, args)


def is_repo(root):
    return git(root, "rev-parse", "--is-inside-work-tree")[0] == 0


def has_head(root):
    return git(root, "rev-parse", "--verify", "-q", "HEAD")[0] == 0


def zlist(root, *args):
    code, out, _ = git(root, *args)
    if code != 0:
        return []
    return [p for p in out.split("\0") if p]


def norm(root, p):
    """도구가 넘긴 경로(절대·역슬래시·./ 포함)를 루트 기준 '/' 경로로."""
    p = p.strip().replace("\\", "/")
    if os.path.isabs(p) or re.match(r"^[A-Za-z]:/", p):
        try:
            p = os.path.relpath(os.path.realpath(p), os.path.realpath(root)).replace("\\", "/")
        except ValueError:
            raise Refuse("프로젝트 밖의 파일입니다: %s" % p)
    while p.startswith("./"):
        p = p[2:]
    p = re.sub(r"/+", "/", p)
    if not p or p == "." or p.startswith("../") or p == "..":
        raise Refuse("프로젝트 밖의 파일입니다: %s" % p)
    return p


def is_test_path(p):
    return any(fnmatch.fnmatchcase(p, pat) for pat in TEST_PATTERNS)


def read_tasks(root):
    """task.md 의 할 일 번호 → 끝났는지. 같은 번호가 여러 번이면 모두 체크돼야 끝."""
    path = Path(root) / "task.md"
    if not path.is_file():
        raise Refuse("task.md 가 없습니다 — /aml:new 부터 하세요.")
    done = {}
    for line in path.read_text(encoding="utf-8").splitlines():
        m = TASK_RE.match(line)
        if m:
            tid, ok = m.group(2), m.group(1) != " "
            done[tid] = done.get(tid, True) and ok
    return done


def dump(obj):
    return json.dumps(obj, ensure_ascii=False, indent=2, sort_keys=True) + "\n"


def write_json(root, rel, obj):
    p = Path(root) / rel
    p.parent.mkdir(parents=True, exist_ok=True)
    p.write_text(dump(obj), encoding="utf-8", newline="\n")


def load_lock_text(text):
    d = json.loads(text)
    ok = (isinstance(d, dict) and d.get("version") == 1
          and isinstance(d.get("tasks"), list) and d["tasks"]
          and isinstance(d.get("tests"), dict) and isinstance(d.get("files"), dict)
          and isinstance(d.get("open"), dict) and isinstance(d.get("history"), list)
          and isinstance(d.get("command"), str) and isinstance(d.get("feature"), str))
    if not ok:
        raise ValueError("형식이 다름")
    return d


def lock_commit(root):
    """이번 회차의 잠금 커밋(.aml/LOCKED 를 마지막으로 새로 담은 커밋)."""
    code, out, _ = git(root, "log", "-1", "--format=%H", "--diff-filter=A", "--", LOCK)
    return out.strip() if code == 0 and out.strip() else None


def lock_in_head(root):
    return has_head(root) and git(root, "cat-file", "-e", "HEAD:./" + LOCK)[0] == 0


def inspect_lock(root):
    """(상태, 잠금, 문제 문장). 상태: none / ok / broken."""
    path = Path(root) / LOCK
    if not path.exists():
        if is_repo(root) and lock_in_head(root):
            return "broken", None, "잠금 파일이 사라졌습니다 (잠금 해제 커밋 없이). git 기록에는 잠금이 남아 있습니다."
        return "none", None, ""
    try:
        lock = load_lock_text(path.read_text(encoding="utf-8"))
    except (ValueError, UnicodeDecodeError):
        return "broken", None, "잠금 파일(.aml/LOCKED)이 깨졌습니다."
    if not is_repo(root):
        return "broken", lock, "잠금 파일은 있는데 git 저장소가 아닙니다."
    if not lock_in_head(root):
        return "broken", lock, "잠금 파일이 커밋되지 않았습니다 (잠금 커밋이 끝나지 않았을 수 있음)."
    return "ok", lock, ""


def require_lock(root):
    state, lock, why = inspect_lock(root)
    if state == "none":
        raise Refuse("잠긴 테스트가 없습니다 (.aml/LOCKED 없음).")
    if state == "broken":
        raise Refuse(why + " → /aml:test 로 상태를 확인하세요.")
    return lock


def dirty_files(root):
    """커밋하지 않은 변경이 있는 파일 (새 파일 포함, .aml/ 제외). 경로는 프로젝트 기준."""
    # porcelain 출력은 저장소 맨 위 기준이라, 프로젝트가 하위 폴더면 앞부분(prefix)을 떼어 낸다.
    prefix = git(root, "rev-parse", "--show-prefix")[1].strip()
    out = zlist(root, "status", "--porcelain", "-z", "-uall", "--", ".")
    files, skip = [], False
    for entry in out:
        if skip:
            skip = False
            continue
        code, path = entry[:2], entry[3:]
        if code[0] in "RC":
            skip = True   # 이름 바꿈은 다음 칸이 옛 이름
        if prefix:
            if not path.startswith(prefix):
                continue
            path = path[len(prefix):]
        if not path.startswith(".aml/"):
            files.append(path)
    return files


def fingerprint(root, p):
    """작업 파일의 지문 = git 이 저장할 때의 blob id (줄바꿈 자동 변환 설정에도 흔들리지 않는다)."""
    if not (Path(root) / p).is_file():
        return None
    code, out, _ = git(root, "hash-object", "--", p)
    return out.strip() if code == 0 else None


def blob_id(root, ref):
    """git 의 한 시점(":경로" = 스테이징, "HEAD:경로" = 커밋)에 있는 내용의 지문. 없으면 None."""
    code, out, _ = git(root, "rev-parse", "-q", "--verify", ref)
    return out.strip() if code == 0 else None


def file_changes(root, lock):
    """잠긴 파일 중 바뀐 것: [(종류, 경로, 달라진 곳들)]. 파일 하나에 한 줄."""
    changes = []
    for p, want in sorted(lock["files"].items()):
        if p in lock["open"]:
            continue
        cur = fingerprint(root, p)
        places = []
        if cur != want:
            places.append("작업 파일")
        if blob_id(root, ":./" + p) != want:
            places.append("스테이징")
        if blob_id(root, "HEAD:./" + p) != want:
            places.append("커밋")
        if places:
            changes.append(("삭제" if cur is None else "수정", p, places))
    return changes


def new_test_files(root, lock):
    found = set()
    lc = lock_commit(root)
    if lc:
        found.update(zlist(root, "diff", "--relative", "--name-only", "-z", "--diff-filter=A", lc, "HEAD"))
    found.update(zlist(root, "diff", "--cached", "--relative", "--name-only", "-z", "--diff-filter=A"))
    found.update(zlist(root, "ls-files", "--others", "--exclude-standard", "-z"))
    return sorted(p for p in found if is_test_path(p) and p not in lock["files"])


def commit(root, paths, *messages):
    args = ["commit", "-q"]
    for m in messages:
        args += ["-m", m]
    code, _, err = git(root, *args, "--", *paths)
    if code != 0:
        raise Refuse("커밋하지 못했습니다: " + err.strip())
    return git(root, "rev-parse", "--short", "HEAD")[1].strip()


def last_round(root):
    code, out, _ = git(root, "log", "-1", "--format=%s%n%b", "--grep=^test: 잠금 해제", "--", ".")
    return [l for l in out.strip().splitlines() if l.strip()][:3] if code == 0 else []


# ── 명령 ──────────────────────────────────────────────────────────────────

def cmd_status(root, a):
    tasks = read_tasks(root)
    if (Path(root) / MUT_REC).exists():
        rec = json.loads((Path(root) / MUT_REC).read_text(encoding="utf-8"))
        print("상태: 되돌리기 남음")
        print("망가뜨려 보기를 하다 멈춘 흔적이 있습니다: %s" % rec.get("file"))
        print("→ mutate-end 로 원본부터 되돌리고 테스트를 다시 돌리세요.")
        return 0
    state, lock, why = inspect_lock(root)
    if state == "broken":
        print("상태: 확인 필요")
        print(why)
        print("→ 무엇이 맞지 않는지 사용자에게 보여 주고 어떻게 할지 물으세요. 새 회차를 만들지 마세요.")
        return 0
    if state == "ok" and lock is not None:
        missing = [t for t in lock["tasks"] if t not in tasks]
        if missing:
            print("상태: 확인 필요")
            print("잠근 할 일이 task.md 에 없습니다: %s" % ", ".join(missing))
            return 0
        left = [t for t in lock["tasks"] if not tasks[t]]
        if left:
            print("상태: go 진행 중")
            print("기능: %s" % lock["feature"])
            print("남은 대상 할 일: %s" % ", ".join(left))
        else:
            print("상태: 마무리 가능")
            print("기능: %s" % lock["feature"])
            print("대상 할 일이 모두 끝났습니다: %s" % ", ".join(lock["tasks"]))
        return 0
    remaining = [t for t, ok in tasks.items() if not ok]
    print("상태: 새로 시작" if remaining else "상태: 대상 없음")
    if remaining:
        print("남은 할 일: %s" % ", ".join(remaining))
        if is_repo(root):
            dirty = dirty_files(root)
            if dirty:
                print("커밋하지 않은 변경: %d개" % len(dirty))
                for p in dirty:
                    print("- %s" % p)
        else:
            print("git 저장소가 아닙니다.")
    for i, line in enumerate(last_round(root) if is_repo(root) else []):
        print(("지난 회차: " if i == 0 else "  ") + line)
    return 0


def cmd_start(root, a):
    read_tasks(root)
    if not is_repo(root):
        raise Refuse("git 저장소가 아닙니다 — /aml:new 와 같은 방법으로 먼저 준비하세요.")
    state, _, why = inspect_lock(root)
    if state != "none":
        raise Refuse("이미 잠금 회차가 있습니다. " + why)
    head = git(root, "rev-parse", "HEAD")[1].strip() if has_head(root) else None
    dirty = dirty_files(root)
    write_json(root, START, {"head": head, "dirty": dirty, "at": now()})
    print("시작 기록: 커밋하지 않은 변경 %d개" % len(dirty))
    for p in dirty:
        print("- %s (잠금에 넣을 수 없음 — 넣어야 하면 먼저 커밋할지 사용자에게 물으세요)" % p)
    return 0


def cmd_lock(root, a):
    tasks = read_tasks(root)
    if not is_repo(root):
        raise Refuse("git 저장소가 아닙니다.")
    if inspect_lock(root)[0] != "none":
        raise Refuse("이미 잠금 회차가 있습니다.")
    sp = Path(root) / START
    if not sp.exists():
        raise Refuse("start 를 먼저 부르세요.")
    start = json.loads(sp.read_text(encoding="utf-8"))
    if not a.command.strip():
        raise Refuse("--command(테스트 실행 명령)가 비었습니다.")
    for t in a.task:
        if t not in tasks:
            raise Refuse("task.md 에 없는 할 일입니다: %s" % t)
        if tasks[t]:
            raise Refuse("이미 끝난 할 일입니다: %s" % t)
    tests = {t: [] for t in a.task}
    for item in a.test:
        if "=" not in item:
            raise Refuse("--test 는 '할일=테스트이름' 형식입니다: %s" % item)
        t, name = item.split("=", 1)
        if t.strip() not in tests:
            raise Refuse("--task 에 없는 할 일의 테스트입니다: %s" % item)
        tests[t.strip()].append(name.strip())
    empty = [t for t, names in tests.items() if not names]
    if empty:
        raise Refuse("테스트가 없는 할 일이 있습니다: %s" % ", ".join(empty))
    files = sorted({norm(root, p) for p in a.file})
    also = sorted({norm(root, p) for p in a.also} - set(files))
    for p in files + also:
        if p.startswith(".aml/"):
            raise Refuse(".aml/ 안의 파일은 넣을 수 없습니다: %s" % p)
        if not (Path(root) / p).is_file():
            raise Refuse("파일이 없습니다: %s" % p)
    mixed = sorted(set(files + also) & set(start.get("dirty", [])))
    if mixed:
        raise Refuse("시작 전부터 커밋하지 않은 사용자 편집이 있던 파일입니다 — 섞일 수 있어 잠그지 않습니다: "
                     + ", ".join(mixed))
    staged = sorted(set(zlist(root, "diff", "--cached", "--relative", "--name-only", "-z")) - set(files + also))
    if staged:
        raise Refuse("다른 파일이 이미 스테이징돼 있습니다 — 함께 커밋될 수 있어 잠그지 않습니다: "
                     + ", ".join(staged))
    lock = {"version": 1, "feature": a.feature, "round": now(), "tasks": list(a.task),
            "tests": tests, "command": a.command, "open": {},
            "files": {p: fingerprint(root, p) for p in files},
            "history": [{"event": "lock", "at": now()}]}
    write_json(root, LOCK, lock)
    paths = files + also + [LOCK]
    code, _, err = git(root, "add", "-f", "--", *paths)
    try:
        if code != 0:
            raise Refuse("git add 실패: " + err.strip())
        short = commit(root, paths, "test: 잠금 — %s" % a.feature)
    except Refuse:
        if has_head(root):
            git(root, "reset", "-q", "--", *paths)
        else:
            git(root, "rm", "-q", "--cached", "--", *paths)
        (Path(root) / LOCK).unlink()
        raise
    sp.unlink()
    print("잠금 완료: 커밋 %s · 지킬 파일 %d개 · 대상 할 일 %s" % (short, len(files), ", ".join(a.task)))
    return 0


def cmd_check(root, a):
    lock = require_lock(root)
    tasks = read_tasks(root)
    changes = file_changes(root, lock)
    print("잠금 확인: 깨끗함" if not changes else "잠금 확인: 바뀜 %d개" % len(changes))
    for kind, p, places in changes:
        print("- %s: %s (%s)" % (kind, p, ", ".join(places)))
    for p, info in sorted(lock["open"].items()):
        print("- 열림: %s (%s)" % (p, info.get("reason", "")))
    for p in new_test_files(root, lock):
        print("- 새 테스트 파일: %s" % p)
    current = norm_task(a.task)
    must = [t for t in lock["tasks"] if tasks.get(t) or t == current]
    may = [t for t in lock["tasks"] if t not in must]
    print("지금 통과해야 하는 테스트:")
    for t in must:
        print("  %s: %s" % (t, ", ".join(lock["tests"].get(t, []))))
    print("아직 실패해도 되는 테스트:")
    for t in may:
        print("  %s: %s" % (t, ", ".join(lock["tests"].get(t, []))))
    print("실행 명령: %s" % lock["command"])
    if changes:
        print("→ 잠긴 파일이 바뀌었습니다. 커밋하지 말고 멈춘 뒤 사용자에게 알리세요.")
    return 1 if changes else 0


def norm_task(t):
    return t.strip() if t else None


def cmd_open(root, a):
    lock = require_lock(root)
    p = norm(root, a.file)
    if p not in lock["files"]:
        raise Refuse("잠긴 파일이 아닙니다: %s" % p)
    if p in lock["open"]:
        raise Refuse("이미 열려 있습니다: %s" % p)
    if not a.reason.strip():
        raise Refuse("--reason(사용자가 승인한 이유)이 비었습니다.")
    lock["open"][p] = {"reason": a.reason.strip(), "at": now()}
    write_json(root, LOCK, lock)
    print("열림: %s — 승인받은 변경만 한 뒤 close 를 부르세요." % p)
    return 0


def cmd_close(root, a):
    lock = require_lock(root)
    p = norm(root, a.file)
    if p not in lock["open"]:
        raise Refuse("열려 있지 않습니다: %s" % p)
    before_text = (Path(root) / LOCK).read_text(encoding="utf-8")
    cur = fingerprint(root, p)
    if cur is None:
        raise Refuse("파일이 없습니다: %s — 테스트를 지우는 변경은 close 로 처리하지 않습니다." % p)
    info = lock["open"].pop(p)
    if cur == lock["files"][p]:
        write_json(root, LOCK, lock)
        print("바뀐 것 없음 — 다시 잠갔습니다: %s" % p)
        return 0
    lock["history"].append({"event": "change", "file": p, "reason": info["reason"],
                            "before": lock["files"][p], "after": cur, "at": now()})
    lock["files"][p] = cur
    write_json(root, LOCK, lock)
    try:
        if git(root, "add", "-f", "--", p, LOCK)[0] != 0:
            raise Refuse("git add 실패")
        short = commit(root, [p, LOCK], "test: 기대값 변경 — %s" % info["reason"])
    except Refuse:
        (Path(root) / LOCK).write_text(before_text, encoding="utf-8", newline="\n")
        raise
    print("다시 잠금: %s · 커밋 %s · progress.md 에 승인 내용을 적어 두세요." % (p, short))
    return 0


def cmd_mutate_start(root, a):
    if (Path(root) / MUT_REC).exists():
        raise Refuse("이미 망가뜨려 보는 중입니다 — mutate-end 를 먼저 부르세요.")
    p = norm(root, a.file)
    src = Path(root) / p
    if not src.is_file():
        raise Refuse("파일이 없습니다: %s" % p)
    state, lock, _ = inspect_lock(root)
    if lock and p in lock["files"]:
        raise Refuse("잠긴 테스트는 망가뜨려 보기 대상이 아닙니다 — 구현 파일을 고르세요: %s" % p)
    (Path(root) / MUT_DIR).mkdir(parents=True, exist_ok=True)
    data = src.read_bytes()
    (Path(root) / MUT_COPY).write_bytes(data)
    write_json(root, MUT_REC, {"file": p, "sha": sha_bytes(data), "at": now()})
    print("보관함: %s — 일부러 바꾸고 테스트를 돌린 뒤 mutate-end 를 부르세요." % p)
    return 0


def cmd_mutate_end(root, a):
    rec_path = Path(root) / MUT_REC
    if not rec_path.exists():
        raise Refuse("망가뜨려 보는 중이 아닙니다.")
    rec = json.loads(rec_path.read_text(encoding="utf-8"))
    target = norm(root, rec.get("file", ""))   # 기록이 프로젝트 밖을 가리키면 거부
    data = (Path(root) / MUT_COPY).read_bytes()
    if sha_bytes(data) != rec["sha"]:
        raise Refuse("보관한 원본이 손상됐습니다 — 기록을 남겨 두고 사용자에게 알리세요: %s" % MUT_COPY)
    dst = Path(root) / target
    dst.parent.mkdir(parents=True, exist_ok=True)
    dst.write_bytes(data)
    if sha_file(dst) != rec["sha"]:
        raise Refuse("되돌린 파일의 지문이 다릅니다: %s" % rec["file"])
    shutil.rmtree(Path(root) / MUT_DIR)
    print("되돌림 확인: %s (지문 같음) — 테스트를 다시 돌려 통과하는지 보세요." % rec["file"])
    return 0


def audit(root, lock):
    """report 와 unlock 이 쓰는 검사: (승인 기록 있음, 확인 불가, 지문이 다름) 목록."""
    ok, doubt, differ = [], [], []
    lc = lock_commit(root)
    original = None
    if lc:
        code, text, _ = git(root, "show", "%s:./%s" % (lc, LOCK))  # 처음 잠금 때의 지문
        try:
            original = load_lock_text(text) if code == 0 else None
        except ValueError:
            original = None
    if original is None:
        doubt.append("처음 잠금 기록을 git 에서 찾을 수 없습니다.")
        expected = dict(lock["files"])
    else:
        expected = dict(original["files"])
        if set(expected) != set(lock["files"]):
            doubt.append("지킬 파일 목록이 처음과 다릅니다: 처음 %s / 지금 %s"
                         % (", ".join(sorted(expected)), ", ".join(sorted(lock["files"]))))
    progress = Path(root) / "progress.md"
    ptext = progress.read_text(encoding="utf-8") if progress.is_file() else ""
    for h in lock["history"]:
        if h.get("event") != "change":
            continue
        f, reason = h.get("file"), h.get("reason", "")
        if f not in expected or h.get("before") != expected[f]:
            doubt.append("%s — 이력이 이어지지 않습니다 (%s)" % (f, reason))
        else:
            expected[f] = h.get("after")
            if reason and ("승인: " + reason) in ptext:   # go 가 남기는 "- 승인: <이유> (사용자)" 줄
                ok.append("%s — %s" % (f, reason))
            else:
                doubt.append("%s — progress.md 에 승인 기록이 없습니다 (%s)" % (f, reason))
    for f in sorted(set(expected) & set(lock["files"])):
        if expected[f] != lock["files"][f]:
            doubt.append("%s — 잠금 파일의 지문이 이력 없이 바뀌었습니다" % f)
    if lc:
        code, out, _ = git(root, "log", "--format=%h %s", "%s..HEAD" % lc, "--", *sorted(lock["files"]))
        for line in out.strip().splitlines():
            short = line.split(" ", 1)[0]
            touched = zlist(root, "show", "--relative", "--name-only", "-z", "--format=", short)
            if not (line.split(" ", 1)[1:] and line.split(" ", 1)[1].startswith("test: 기대값 변경")
                    and LOCK in touched):
                doubt.append("잠금 밖 커밋이 잠긴 파일을 바꿨습니다: %s" % line)
    for p in sorted(lock["open"]):
        doubt.append("%s — 열린 채로 남아 있습니다" % p)
    for kind, p, places in file_changes(root, lock):
        differ.append("%s: %s (%s)" % (kind, p, ", ".join(places)))
    return ok, doubt, differ


def cmd_report(root, a):
    lock = require_lock(root)
    ok, doubt, differ = audit(root, lock)
    problems = len(doubt) + len(differ)
    print("잠금 이력: 문제 없음" if not problems else "잠금 이력: 문제 %d개" % problems)
    for title, items in (("승인 기록 있음", ok), ("승인 확인 불가", doubt), ("지문이 다름", differ)):
        print("%s: %d" % (title, len(items)))
        for it in items:
            print("  - %s" % it)
    if problems:
        print("→ 멈추고 사용자에게 위 내용을 쉬운 말로 보여 주세요.")
    return 1 if problems else 0


def cmd_unlock(root, a):
    lock = require_lock(root)
    if (Path(root) / MUT_REC).exists():
        raise Refuse("망가뜨려 보기를 되돌리지 않았습니다 — mutate-end 를 먼저 부르세요.")
    tasks = read_tasks(root)
    left = [t for t in lock["tasks"] if not tasks.get(t)]
    if left:
        raise Refuse("아직 끝나지 않은 대상 할 일이 있습니다: %s" % ", ".join(left))
    ok, doubt, differ = audit(root, lock)
    if (doubt or differ) and not (a.accept or "").strip():
        raise Refuse("잠금 이력에 문제가 있습니다(report 참고). 사용자가 확인하고 받아들이면 --accept \"이유\" 로 다시 부르세요.")
    changes = sum(1 for h in lock["history"] if h.get("event") == "change")
    summary = "대상 할 일 %d개 · 지킨 파일 %d개 · 기대값 변경 %d번 (승인 기록 있음 %d / 확인 불가 %d)" % (
        len(lock["tasks"]), len(lock["files"]), changes, len(ok), len(doubt))
    msgs = ["test: 잠금 해제 — %s" % lock["feature"], summary]
    if doubt or differ:
        msgs.append("받아들인 문제: %s" % a.accept.strip())
    if git(root, "rm", "-q", "-f", "--", LOCK)[0] != 0:
        raise Refuse("잠금 파일을 지우지 못했습니다.")
    try:
        short = commit(root, [LOCK], *msgs)
    except Refuse:
        git(root, "reset", "-q", "--", LOCK)
        git(root, "checkout", "--", LOCK)
        raise
    print("잠금 해제: 커밋 %s" % short)
    print(summary)
    return 0


def main(argv=None):
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8")
        sys.stderr.reconfigure(encoding="utf-8")
    ap = argparse.ArgumentParser(prog="testlock.py", description="/aml:test 의 잠금 계산")
    ap.add_argument("--root", default=".", help="프로젝트 루트 (기본: 지금 폴더)")
    sub = ap.add_subparsers(dest="cmd", required=True)
    sub.add_parser("status")
    sub.add_parser("start")
    p = sub.add_parser("lock")
    p.add_argument("--feature", required=True)
    p.add_argument("--task", action="append", required=True)
    p.add_argument("--test", action="append", required=True)
    p.add_argument("--command", required=True)
    p.add_argument("--file", action="append", required=True)
    p.add_argument("--also", action="append", default=[])
    p = sub.add_parser("check")
    p.add_argument("--task")
    p = sub.add_parser("open")
    p.add_argument("--file", required=True)
    p.add_argument("--reason", required=True)
    p = sub.add_parser("close")
    p.add_argument("--file", required=True)
    p = sub.add_parser("mutate-start")
    p.add_argument("--file", required=True)
    sub.add_parser("mutate-end")
    sub.add_parser("report")
    p = sub.add_parser("unlock")
    p.add_argument("--accept", default="")
    a = ap.parse_args(argv)
    root = os.path.abspath(a.root)
    handler = {"status": cmd_status, "start": cmd_start, "lock": cmd_lock, "check": cmd_check,
               "open": cmd_open, "close": cmd_close, "mutate-start": cmd_mutate_start,
               "mutate-end": cmd_mutate_end, "report": cmd_report, "unlock": cmd_unlock}[a.cmd]
    try:
        return handler(root, a)
    except Refuse as e:
        print("거부: %s" % e)
        return 1


if __name__ == "__main__":
    sys.exit(main())
