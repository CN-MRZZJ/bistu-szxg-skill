"""Query BISTU second-classroom activities, credits, and application options."""

import argparse
import json
import os
import re
import sys
from decimal import Decimal
from pathlib import Path
from urllib.parse import parse_qs, quote, urlencode, unquote_plus, urlsplit

import requests


SSO = "https://sso.bistu.edu.cn"
SZXG = "https://szxg.bistu.edu.cn"
MOBILE = "https://ydxg.bistu.edu.cn"
MOBILE_HOME = "/webApp/xuegong/index.html#/index/home"
MODULES = (
    "思想成长与品德修养",
    "实践实习与志愿公益",
    "学术科技与创新创业",
    "艺术审美与文体活动",
    "技能培训认证",
)
QUERIES = {
    "activities": ("/syt/stDmkjHdcylb/queryPage.htm", {"sfkbm": "是", "approveStatus": "通过", "type": "hdbm"}),
    "my-activities": ("/syt/stDmkjHdcylb/signupList.htm", {"type": "hdlb"}),
    "history": ("/syt/stDmkjHdcylb/queryPage.htm", {"sfkbm": "否", "type": "cyjl"}),
    "records": ("/syt/stDmkjXfrd/groupList.htm", {}),
    "evaluation": ("/syt/zhcp/xscj/querylist.htm", {"mark": "score_zhcp", "zhcpcjlx": "zhcpcj"}),
    "applications": ("/syt/stDmkjXfrd/myApplyList.htm", {"type": "xfrd"}),
}


def body(response):
    response.raise_for_status()
    return response.json()


def login_szxg(session, username, password):
    # Reuse the installed BISTU skill's SM2 implementation.
    helper = Path.home() / ".codex/skills/bistu-wise-skill/scripts"
    if not (helper / "jwxt.py").is_file():
        raise ValueError("Missing bistu-wise-skill/scripts/jwxt.py for SM2 encryption")
    sys.path.insert(0, str(helper))
    from jwxt import encrypt_password

    service = {"service": SZXG + "/oauth/callback"}
    session.get(SSO + "/login", params=service, allow_redirects=False, timeout=20).raise_for_status()
    rules = body(session.get(SSO + "/api/reset/rules", timeout=20))
    flow = json.loads(unquote_plus(session.cookies["COOKIE_INFO"]))["data"]["flowKey"]
    encrypted = encrypt_password(rules["data"]["encrypt"]["publicKey"], password)
    login = body(session.post(SSO + "/username-password/login", json={
        "flowKey": flow, "username": username, "password": encrypted,
    }, allow_redirects=False, timeout=20))
    if str(login.get("code")) != "666666":
        raise ValueError("School SSO rejected the login")
    session.cookies.set("TGC", login["data"]["tgc"], domain="sso.bistu.edu.cn", path="/")
    callback = session.get(SSO + "/login", params=service, timeout=20)
    callback.raise_for_status()
    url = urlsplit(callback.url)
    if url.netloc != "szxg.bistu.edu.cn" or url.path != "/oauth/callback":
        raise ValueError("School SSO did not return to the SZxg callback")
    ticket = parse_qs(url.query)["ticket"][0]

    script = session.get(SZXG + "/api/sec_js", timeout=20)
    script.raise_for_status()
    values = re.findall(r'return "((?:\\x[0-9a-f]{2})+)";', script.text)
    prefix, modulus_hex, exponent_hex = (
        bytes.fromhex(value.replace("\\x", "")).decode("ascii") for value in values
    )
    modulus, exponent = int(modulus_hex, 16), int(exponent_hex, 16)
    size = 2 * ((modulus.bit_length() - 1) // 16)
    value = quote(prefix + ticket, safe="~!*'()").encode("ascii")
    blocks = []
    for offset in range(0, len(value), size):
        number = int.from_bytes(value[offset:offset + size], "little")
        encrypted = format(pow(number, exponent, modulus), "x")
        blocks.append(encrypted.zfill(((len(encrypted) + 3) // 4) * 4))

    result = body(session.post(SZXG + "/api/cas/callback", data="ticket=" + " ".join(blocks),
                               headers={"Content-Type": "application/x-www-form-urlencoded; charset=UTF-8",
                                        "Origin": SZXG, "Referer": SZXG + "/oauth/callback"}, timeout=20))
    if result.get("code") != 0:
        raise ValueError("SZxg rejected the CAS ticket")
    session.headers["Authorization"] = result["data"]["access_token"]


def mobile_jump(szxg, route):
    portal = MOBILE + "/portalOpen.jsp?" + urlencode({"url": route, "tabName": "Second classroom"})
    result = body(szxg.get(SZXG + "/api/service-center/front/sso-link", params={"url": portal}, timeout=20))
    if result.get("code") == 401:
        szxg.headers["Authorization"] = "Bearer " + szxg.headers["Authorization"]
        result = body(szxg.get(SZXG + "/api/service-center/front/sso-link", params={"url": portal}, timeout=20))
    if result.get("code") != 0:
        raise ValueError("SZxg did not issue a mobile sign-in ticket")
    jump = result["data"]["url"]
    url = urlsplit(jump)
    if url.scheme != "https" or url.netloc != "ydxg.bistu.edu.cn" or url.path != "/portalOpen.jsp":
        raise ValueError("Unexpected mobile sign-in address")
    return jump


def login_mobile(szxg, mobile):
    jump = mobile_jump(szxg, MOBILE_HOME)
    mobile.get(jump, timeout=20, allow_redirects=False).raise_for_status()
    params = parse_qs(urlsplit(jump).query)
    result = body(mobile.post(MOBILE + "/fromPortal/open.htm",
                              data={key: params[key][0] for key in ("ticket", "roleName")},
                              headers={"X-Requested-With": "XMLHttpRequest", "Origin": MOBILE,
                                       "Referer": MOBILE + "/portalOpen.jsp"}, timeout=20))
    if not result.get("success"):
        raise ValueError("Mobile student affairs rejected the sign-in ticket")
    identity = body(mobile.get(MOBILE + "/yiban/api/getUserInfo.htm", timeout=20))
    if identity.get("roleKey") != "个人" or not identity.get("userId"):
        raise ValueError("Mobile student affairs did not establish a personal session")


def read_credits(session, username, year):
    credits = dict.fromkeys(MODULES, Decimal(0))
    for semester in (1, 2):
        term = f"{year}-{semester}"
        page = 0
        while True:
            result = body(session.post(MOBILE + "/syt/stDmkjXfrd/groupList.htm", data={
                "pageIndex": page, "pageSize": 20, "xh": username, "xnxq": term,
            }, timeout=20))
            rows = result["data"]
            if not isinstance(rows, list) or (not rows and result["total"] > 0):
                raise ValueError(f"Invalid credit page for {term}")
            for row in rows:
                if str(row["XH"]) != username:
                    raise ValueError("Credit response contains another account")
                category = row["XMMC"]
                if category not in credits:
                    raise ValueError(f"Unmapped credit category for {term}")
                credits[category] += Decimal(str(row["XFSL"]))
            page += 1
            if page >= result["totalPage"]:
                break
    return credits


def assess(credits, grade):
    target, multiplier = ((25, 3), (20, 4), (20, 4), (15, 5))[grade - 1]
    checks = (
        ("德育", MODULES[0], 4, 60),
        ("体美", MODULES[3], 2, 76),
        ("劳育", MODULES[1], 2, 84),
    )
    total = sum(credits.values())
    gates = {name: {"earned": str(credits[module]), "required": threshold,
                    "met": credits[module] >= threshold}
             for name, module, threshold, _ in checks}
    cap = min((limit for name, _, _, limit in checks if not gates[name]["met"]), default=100)
    raw = min(total, target) * multiplier + max(total - target, 0) * 2
    return {"credits": {name: str(value) for name, value in credits.items()},
            "total": str(total), "guidance_credits": target, "meets_guidance": total >= target,
            "minimums": gates,
            "meets_all_minimums": all(gate["met"] for gate in gates.values()),
            "uncapped_score": str(raw), "score_cap": cap, "score": str(min(raw, cap))}


def mobile_post(session, path, form=None):
    return body(session.post(MOBILE + path, data=form or {}, timeout=20))


def options(session, args):
    projects = mobile_post(session, "/syt/stDmkjHdcylb/activityCategory.htm")["info"]
    if not args.project:
        return {"projects": [{"name": item["name"], "id": item["id"]} for item in projects]}
    selected = next((item for item in projects if item["name"] == args.project), None)
    if selected is None:
        raise ValueError("Choose a project returned by application-options")
    categories = mobile_post(session, "/syt/stDektHdfl/queryVo.htm", {"parentId": selected["id"]})["info"]
    levels = mobile_post(session, "/syt/stDmkjCode/queryList.htm", {"type": "hdjb"})["info"]
    if not args.category:
        term = session.post(MOBILE + "/syt/stDmkjHd/getParamValue.htm",
                            data={"param": "第二课堂活动学期"}, timeout=20)
        term.raise_for_status()
        return {"project": args.project, "categories": [{"name": item["name"], "id": item["id"]}
                                                       for item in categories],
                "levels": [item["name"] for item in levels], "default_term": term.text.strip(),
                "terms": mobile_post(session, "/code/codexnxq/list.htm"),
                "awards": mobile_post(session, "/syt/stDmkjXfrd/getHjqk.htm"),
                "organizers": [item["name"] for item in mobile_post(session, "/syt/sgxt/common/querydwb.htm")]}
    category = next((item for item in categories if item["name"] == args.category), None)
    if category is None or args.level not in {item["name"] for item in levels}:
        raise ValueError("Use a category and level returned by application-options")
    result = mobile_post(session, "/syt/stDmkjHdflXflx/queryList.htm",
                         {"hdfl": args.category + "-" + args.project, "hdjb": args.level})
    if not result.get("success"):
        raise ValueError("The system could not load the score standards")
    return {"project": args.project, "category": args.category, "category_id": category["id"],
            "level": args.level, "standards": [{"name": item["xfmc"], "range": item["sl"]}
                                              for item in result["info"] if item["xfmc"] != "测试"]}


def query(session, username, args):
    if args.command == "assess":
        return {"year": args.year, "grade": args.grade,
                **assess(read_credits(session, username, args.year), args.grade)}
    if args.command == "summary":
        return mobile_post(session, "/syt/stDmkjHdHxfjl/queryXfSummaryByCategory.htm")
    if args.command == "application-options":
        return options(session, args)

    path, defaults = QUERIES[args.command]
    form = {**defaults, "pageIndex": args.page - 1, "pageSize": 20}
    if args.command == "activities" and args.open_only:
        form["status"] = "报名中"
    if args.command == "records":
        form["xh"] = username
        if args.term:
            form["xnxq"] = args.term
    result = mobile_post(session, path, form)
    rows = result["data"]
    if not isinstance(rows, list):
        raise ValueError("Invalid list response")
    return {"page": args.page, "total_pages": result["totalPage"], "total": result["total"], "rows": rows}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    commands = parser.add_subparsers(dest="command", required=True)
    assessment = commands.add_parser("assess", help="Assess credits and performance for one academic year")
    assessment.add_argument("year", help="Academic year, e.g. 2025-2026")
    assessment.add_argument("grade", type=int, choices=range(1, 5), help="Grade in that academic year")
    for name in QUERIES:
        command = commands.add_parser(name)
        command.add_argument("--page", type=int, default=1)
        if name == "activities":
            command.add_argument("--open-only", action="store_true")
        if name == "records":
            command.add_argument("--term", help="Semester, e.g. 2025-2026-1")
    commands.add_parser("summary", help="Read cumulative credits by category")
    application = commands.add_parser("application-options", help="Read the recognition form options")
    application.add_argument("--project")
    application.add_argument("--category")
    application.add_argument("--level")
    commands.add_parser("open", help="Open second classroom in the default browser")
    argv = sys.argv[1:]
    if argv and re.fullmatch(r"\d{4}-\d{4}", argv[0]):
        argv = ["assess", *argv]
    args = parser.parse_args(argv)
    if args.command == "assess":
        if not re.fullmatch(r"20[0-9]{2}-20[0-9]{2}", args.year) or int(args.year[5:]) != int(args.year[:4]) + 1:
            parser.error("year must contain consecutive years, e.g. 2025-2026")
    if getattr(args, "page", 1) < 1:
        parser.error("--page must be at least 1")
    if args.command == "application-options" and (args.category or args.level):
        if not (args.project and args.category and args.level):
            parser.error("Provide --project, --category and --level together for score standards")
    username = os.environ.get("BISTU_USERNAME", "").strip()
    password = os.environ.get("BISTU_PASSWORD")
    if not username or not password:
        parser.error("Set BISTU_USERNAME and BISTU_PASSWORD in the process environment")
    try:
        with requests.Session() as szxg, requests.Session() as mobile:
            login_szxg(szxg, username, password)
            if args.command == "open":
                import webbrowser
                jump = mobile_jump(szxg, MOBILE_HOME)
                if not webbrowser.open(jump):
                    raise ValueError("Could not launch the default browser")
                result = {"opened": True}
            else:
                login_mobile(szxg, mobile)
                result = query(mobile, username, args)
    except (requests.RequestException, KeyError, ValueError, ImportError, ArithmeticError) as error:
        print(f"Second-classroom query failed ({type(error).__name__}).", file=sys.stderr)
        return 1
    sys.stdout.reconfigure(encoding="utf-8")
    print(json.dumps(result, ensure_ascii=False, indent=2))
    return 0


if __name__ == "__main__":
    sys.exit(main())
