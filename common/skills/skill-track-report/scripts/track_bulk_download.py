#!/usr/bin/env python3
# ============================================================================
# track_bulk_download.py — IPT Track 增量整库同步 + 本地过滤（2026-11-30 定型）
# ============================================================================
# 设计（用户要求）：原始数据常驻本地 skill data 目录；平时只增量下载有更新的
# 条目（对比列表页 Last Change 秒级时间戳），--refresh 才全量重下（周期校准）。
#
# 数据目录：scripts/data/<project>/
#   LIST.html                当前列表快照（原始 HTML）
#   LIST_<date>.html         每次全量刷新时的按日期归档
#   snapshot.json            {defect_id: {"last": "MM/DD/YYYY HH:MM:SS", "file": ...}}
#   details/d<ID>.html       详情原始 HTML（按 Defect ID 命名）
#   all_details_<date>.json  全量解析快照（全量刷新时更新）
#   track_<person>_<date>.json/.csv  过滤结果
#
# 已固化路径（试错结论，勿改）：
#   - 服务器只开 443，80 端口 TCP 不通
#   - 必须保持 Host 短名 track.example.invalid（--resolve），完整域名走 HTTP/2 会话失效
#   - 详情 URL DefectMain.aspx?cmdAction=ToForm&Bookmark=N 返回 302，必须 -L
#   - 表单字段两类：ctlSynopsis/ctlDetail/ctlComments/ctlRtCause 在 <TEXTAREA>；
#     ctlDefectID/ctlStatus/ctlAssignTo/ctlPriority 在 <INPUT VALUE>
#
# 用法：
#   track_bulk_download.py                                # 增量同步 P9500AG7 + 过滤 Joshua He
#   track_bulk_download.py --person "SamXS Huang"         # 同一缓存换人过滤（不访问服务器多取数据）
#   track_bulk_download.py --refresh                      # 全量重下（列表每页也按日期归档）
#   track_bulk_download.py --offline                      # 只用本地缓存过滤，完全不联网
#   track_bulk_download.py --project P9500AG7 --status "(not Closed)"
#
# 凭据：默认 skill 内授权测试账号；可 TRACK_USER/TRACK_PASS 覆盖。不写入脚本之外。
# 只读承诺：全程 GET/登录 POST，无 Track 写操作。
# ============================================================================
import argparse, csv, html as H, json, os, re, shutil, subprocess, sys, time, urllib.parse
from collections import Counter
from datetime import date

BASE_HOST = 'track.example.invalid'                 # Host 头必须的短名形态
IP = '192.0.2.12'                     # getent hosts track.example.invalid
BASE = 'https://track.example.invalid/ipCTrack'
SKILL_DATA = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), 'data')  # skill 根下 data/
DEFAULT_USER, DEFAULT_PASS = 'EXAMPLE_USER', 'EXAMPLE_USER'
CMT_HEADER = re.compile(r'\d{2}/\d{2}/\d{4} \d{2}:\d{2}:\d{2} [^:>]{1,40}:>')
LIST_ROW = re.compile(
    r'<A class=lstID HREF="[^"]*Bookmark=(\d+)[^"]*">(\d+)</A>(.*?)</TR>', re.S | re.I)

COOKIE = ''

def curl(url, data=None, out=None, follow=True):
    cmd = ['curl', '-sk', '--resolve', f'{BASE_HOST}:443:{IP}',
           '-b', COOKIE, '-c', COOKIE]
    if follow:
        cmd.append('-L')
    if data is not None:
        body = data if isinstance(data, str) else '&'.join(data)
        cmd += ['--data', body]
    if out:
        cmd += ['-o', out]
    cmd.append(url if url.startswith('http') else f'{BASE}/{url}')
    r = subprocess.run(cmd, capture_output=True, text=True, timeout=120)
    return r.stdout

def val_input(raw, name):
    m = re.search(rf'name="{name}"[^>]*value="([^"]*)"', raw, re.I)
    return H.unescape(m.group(1)).strip() if m else ''

def val_textarea(raw, name):
    m = re.search(rf'<TEXTAREA NAME="{name}"[^>]*>(.*?)</TEXTAREA>', raw, re.S | re.I)
    return H.unescape(m.group(1)).strip() if m else ''

def parse_list(lh):
    """列表行 -> {id: last_change}；同时返回 bookmark 映射（详情 URL 每次会话有效）。"""
    info = {}
    for bm, did, rest in LIST_ROW.findall(lh):
        cells = [H.unescape(re.sub(r'<[^>]+>', ' ', c)).strip()
                 for c in re.findall(r'<TD[^>]*>(.*?)</TD>', rest, re.S | re.I)]
        info[did] = {'bookmark': bm, 'last': cells[9] if len(cells) > 9 else ''}
    return info

def parse_detail(path):
    raw = open(path, encoding='utf-8', errors='replace').read()
    authors = [re.sub(r'.*\d{2}:\d{2}:\d{2} ', '', h).rstrip('>').strip()
               for h in CMT_HEADER.findall(val_textarea(raw, 'ctlComments'))]
    return {
        'id': val_input(raw, 'ctlDefectID'),
        'status': val_input(raw, 'ctlStatus') or val_textarea(raw, 'ctlStatus'),
        'owner': val_input(raw, 'ctlAssignTo') or val_textarea(raw, 'ctlAssignTo'),
        'priority': val_input(raw, 'ctlPriority') or val_textarea(raw, 'ctlPriority'),
        'synopsis': val_textarea(raw, 'ctlSynopsis'),
        'authors': authors,
    }

# 最新处理结果（2026-11-30 用户口径）：Fixed 等发版/验证；其余从最新回复提取等待对象+动作
def latest_result(status, cmt):
    first = cmt.split('--------------------------------------------------')[0].strip()
    m = re.match(r'\d{2}/\d{2}/\d{4} \d{2}:\d{2}:\d{2} ([^:>]+):>\s*(.*)', first, re.S)
    who, body = (m.group(1).strip(), ' '.join(m.group(2).split())) if m else ('', first)
    st = status.strip().lower()
    if st == 'closed':
        return '已关闭'
    if st == 'verified':
        return '已验证，待关闭'
    if st == 'fixed':
        vm = re.search(r'1\.\d{2}', body)
        if vm:
            return f'等待 BMC {vm.group(0)} 发版后验证'
        if re.search(r'等(新版|新.*发布|待有环境)', body) or 'sensor table' in body.lower():
            return '等待新版文档/环境后验证'
        return '已修复，待回归验证'
    target = ''
    for pat, name in [(r'请\s*(SIT)', 'SIT'), (r'麻烦看一下.*?(Perry|Sam|Lei|Amin|Andy)', None),
                      (r'Hi[\s,，]+([A-Z][a-z]+)', None), (r'(Sam|SIT|PM|Perry|Lei|Amin|Vincent|Andy)', None)]:
        mm2 = re.search(pat, body, re.I)
        if mm2:
            target = name or mm2.group(1)
            break
    if not target:
        target = who or '对方'
    act = ''
    for line in body.replace('\r', '').split('\n'):
        line = line.strip()
        if line and not re.match(r'^(hi|hello|dear|sam|perry|lei|amin|andy|vincent)[\s,:，]*$', line, re.I):
            act = line[:40]
            break
    return f'等待 {target}：{act}' if act else f'等待 {target} 跟进'

def login(user, pwd):
    curl(f'{BASE}/Default.aspx')
    curl(f'{BASE}/Default.aspx',
         data=[f'txtUserID={user}', f'txtPassword={pwd}', 'cmdAction=Login'], follow=False)
    mm = curl(f'{BASE}/DefectMain.aspx')
    if 'Logoff' not in mm:
        sys.exit('FAIL: 未登录（检查凭据/网络）')
    return mm

def main():
    global COOKIE
    ap = argparse.ArgumentParser()
    ap.add_argument('--project', default='P9500AG7')
    ap.add_argument('--person', default='Joshua He')
    ap.add_argument('--status', default='(All)')
    ap.add_argument('--headline', default='host-bmc',
                    help='标题含任一关键字（逗号分隔，不区分大小写）也纳入相关集；空串关闭')
    ap.add_argument('--brief', action='store_true', help='输出简报 markdown（需要处理的 track），并返回 JSON 概览到 stdout 尾部')
    ap.add_argument('--refresh', action='store_true', help='忽略 Last Change，全量重下')
    ap.add_argument('--offline', action='store_true', help='只用本地缓存，不联网')
    a = ap.parse_args()

    ddir = os.path.join(SKILL_DATA, a.project)
    detdir = os.path.join(ddir, 'details')
    os.makedirs(detdir, exist_ok=True)
    COOKIE = os.path.join(ddir, 'cookies.txt')
    listf = os.path.join(ddir, 'LIST.html')
    snapf = os.path.join(ddir, 'snapshot.json')
    snap = json.load(open(snapf)) if os.path.exists(snapf) else {}
    today = date.today().strftime('%Y%m%d')
    user = os.environ.get('TRACK_USER', DEFAULT_USER)
    pwd = os.environ.get('TRACK_PASS', DEFAULT_PASS)

    if not a.offline:
        mm = login(user, pwd)
        m = re.search(rf'<OPTION VALUE=(\d+)[^>]*>{re.escape(a.project)}</OPTION>', mm)
        if not m:
            opts = re.findall(r'<OPTION VALUE=(\d+)[^>]*>([^<]+)</OPTION>', mm)
            sys.exit(f'FAIL: 找不到项目 {a.project}，可选: {opts}')
        # GO 查询 → 列表快照
        curl(f'{BASE}/DefectMain.aspx',
             data=['rdoFuncType=View', f'lstProjects={m.group(1)}',
                   f'lstStatus={urllib.parse.quote(a.status)}', 'lstClassType=',
                   'BrowserType=Netscape', 'cmdAction=GO'], follow=False)
        curl(f'{BASE}/DefectList.aspx?cmdAction=List', out=listf)
        lh = open(listf, encoding='utf-8', errors='replace').read()
        cur = parse_list(lh)
        if not cur:
            sys.exit('FAIL: 列表 0 条（查询口径或会话异常）')

        # ---- 增量：只下载新增/Last Change 变化的条目 ----
        need = [did for did, v in cur.items()
                if a.refresh or did not in snap or snap[did].get('last') != v['last']]
        t0 = time.time()
        for did in need:   # 新增/更新的条目重新下载
            bm = cur[did]['bookmark']
            curl(f'{BASE}/DefectMain.aspx?cmdAction=ToForm&Bookmark={bm}',
                 out=os.path.join(detdir, f'd{did}.html'))
            time.sleep(0.3)
        snap = {did: {'last': cur[did]['last'], 'file': f'details/d{did}.html'} for did in cur}
        gone = sorted(set(json.load(open(snapf)) if os.path.exists(snapf) else {}) - set(cur))
        json.dump(snap, open(snapf, 'w'), ensure_ascii=False, indent=1)
        if a.refresh:
            json.dump([parse_detail(os.path.join(detdir, f'd{did}.html')) for did in sorted(snap)],
                      open(os.path.join(ddir, f'all_details_{today}.json'), 'w'), ensure_ascii=False, indent=1)
            shutil.copy(listf, os.path.join(ddir, f'LIST_{today}.html'))
        print(f'列表 {len(cur)} 条 | 新增/更新 {len(need)} 条 | 下载耗时 {time.time()-t0:.1f}s')
        if gone:
            print(f'列表中消失（已删/移出过滤): {gone}')
    else:
        lh = open(listf, encoding='utf-8', errors='replace').read() if os.path.exists(listf) else ''
        cur = parse_list(lh)
        print(f'--offline：使用本地缓存 {len(snap)} 条')

    # ---- 本地解析 + 过滤（owner ∪ replied，按 Defect ID 去重）----
    recs, miss = [], []
    for did in sorted(snap):
        f = os.path.join(ddir, snap[did]['file'])
        if not os.path.exists(f):
            miss.append(did); continue
        recs.append(parse_detail(f))
    if miss:
        print('WARN 缺详情文件:', miss)

    main_rows = {}
    headlines = [h.strip().lower() for h in (a.headline or '').split(',') if h.strip()]
    prev_ids = set()
    # 上一份过滤结果（判"新增相关"）
    import glob as _glob
    old = sorted(_glob.glob(os.path.join(ddir, f'track_{a.person.replace(" ", "")}_*.json')))
    same_day = os.path.join(ddir, f'track_{a.person.replace(" ", "")}_{today}.json')
    # Repeated runs on one date must compare with the saved pre-run related set.
    previous = same_day if os.path.isfile(same_day) else (old[-1] if old else None)
    if previous:
        try:
            with open(previous, encoding='utf-8') as fp:
                prev_ids = {r['id'] for r in json.load(fp)}
        except (OSError, json.JSONDecodeError, TypeError, KeyError) as exc:
            raise RuntimeError(f'无法读取上一份相关集 {previous}: {exc}') from exc
    for r in recs:
        if not r['id']:
            continue
        reason = []
        if r['owner'] == a.person:
            reason.append('Owner')
        if any(x.rstrip(':') == a.person for x in r['authors']):
            reason.append('replied')
        if headlines and any(h in r['synopsis'].lower() for h in headlines):
            reason.append('headline')
        if reason:
            is_new = r['id'] not in prev_ids
            fd = os.path.join(ddir, snap[r['id']]['file'])
            cmt = val_textarea(open(fd, encoding='utf-8', errors='replace').read(), 'ctlComments') if os.path.exists(fd) else ''
            main_rows[r['id']] = {'id': r['id'], 'status': r['status'], 'priority': r['priority'],
                                  'owner': r['owner'], 'reason': '+'.join(reason), 'synopsis': r['synopsis'],
                                  'latest': latest_result(r['status'], cmt), 'new': is_new}
    rows = sorted(main_rows.values(), key=lambda x: x['id'])

    tag = a.person.replace(' ', '')
    jf = os.path.join(ddir, f'track_{tag}_{today}.json')
    cf = os.path.join(ddir, f'track_{tag}_{today}.csv')
    json.dump(rows, open(jf, 'w'), ensure_ascii=False, indent=1)
    with open(cf, 'w', newline='', encoding='utf-8-sig') as fp:
        w = csv.DictWriter(fp, fieldnames=['id', 'status', 'priority', 'owner', 'reason', 'latest', 'synopsis', 'new'])
        w.writeheader(); w.writerows(rows)

    print(f'\n=== {a.project} {a.status} | 与 {a.person} 相关（owner∪replied∪headline 去重）: {len(rows)} 条 ===')
    print('owner-only:', sum(1 for v in rows if v['reason'] == 'Owner'),
          '| owner+replied:', sum(1 for v in rows if v['reason'] == 'Owner+replied'),
          '| replied-only:', sum(1 for v in rows if v['reason'] == 'replied'),
          '| headline:', sum(1 for v in rows if 'headline' in v['reason']),
          '| 新增相关:', sum(1 for v in rows if v['new']))
    print('status:', dict(Counter(v['status'] for v in rows)))
    print('priority:', dict(Counter(v['priority'] for v in rows)))
    for v in rows:
        print(f"{v['id']} | {v['status']:<9} | {v['priority']:<6} | {v['reason']:<13} | {'NEW ' if v['new'] else ''}| {v['synopsis'][:70]}")
    print(f'\n输出: {jf}\n      {cf}')
    print(f'链接模板: {BASE}/Defect.aspx?ID=<defect-id>')

    if a.brief:
        terminal_statuses = {'closed', 'fixed', 'verified'}

        def _status(v):
            return v['status'].strip().lower()

        completed = [v for v in rows if _status(v) in terminal_statuses]
        need_action = [v for v in rows
                       if _status(v) not in terminal_statuses
                       and _status(v) != 'answered'
                       and v['owner'].strip() == a.person]
        answered = [v for v in rows
                    if _status(v) == 'answered' and _status(v) not in terminal_statuses]
        other_owner = [v for v in rows
                       if _status(v) not in terminal_statuses
                       and _status(v) != 'answered'
                       and v['owner'].strip()
                       and v['owner'].strip() != a.person]
        classified_ids = {v['id'] for group in (completed, need_action, answered, other_owner) for v in group}
        other_pending = [v for v in rows if v['id'] not in classified_ids]
        sections = [
            ('本人待处理', need_action,
             [('ID', 'id'), ('状态', 'status'), ('优先级', 'priority'), ('Owner', 'owner'),
              ('相关性', 'reason'), ('最新处理结果', 'latest'), ('标题', 'synopsis')]),
            ('已完结（Closed / Fixed / Verified）', completed,
             [('ID', 'id'), ('状态', 'status'), ('Owner', 'owner'),
              ('最新处理结果', 'latest'), ('标题', 'synopsis')]),
            ('已回复（Answered）', answered,
             [('ID', 'id'), ('状态', 'status'), ('优先级', 'priority'), ('Owner', 'owner'),
              ('相关性', 'reason'), ('最新处理结果', 'latest'), ('标题', 'synopsis')]),
            ('其他 Owner（非终态）', other_owner,
             [('ID', 'id'), ('状态', 'status'), ('优先级', 'priority'), ('Owner', 'owner'),
              ('相关性', 'reason'), ('最新处理结果', 'latest'), ('标题', 'synopsis')]),
            ('其他未完结 / 待分类', other_pending,
             [('ID', 'id'), ('状态', 'status'), ('优先级', 'priority'), ('Owner', 'owner'),
              ('相关性', 'reason'), ('最新处理结果', 'latest'), ('标题', 'synopsis')]),
        ]
        category_ids = [v['id'] for _, group, _ in sections for v in group]
        if len(category_ids) != len(rows) or len(set(category_ids)) != len(rows):
            raise ValueError('Brief categories must partition every related Track exactly once')
        # 更新式简报：固定文件名与标题（用户口径：只维护一个文件），日期写在正文
        rpt = f'{a.project} Host BMC track 状态'
        bf = os.path.join(ddir, f'{a.project} Host BMC track 状态.md')
        hf = os.path.join(ddir, f'{a.project} Host BMC track 状态.html')
        with open(bf, 'w', encoding='utf-8') as fp:
            fp.write(f'# {rpt}\n\n')
            fp.write(f'- 更新日期: {today}；总相关 {len(rows)} 条（新增相关 {sum(1 for v in rows if v["new"])}）\n')
            fp.write(f'- 分类：本人待处理 {len(need_action)}；已完结 {len(completed)}；已回复 {len(answered)}；其他 Owner {len(other_owner)}；其他未完结/待分类 {len(other_pending)}\n')
            fp.write(f'- 过滤口径：owner ∪ replied ∪ headline({a.headline})\n\n')
            for title, group, columns in sections:
                fp.write(f'## {title}（{len(group)}）\n\n')
                fp.write('| ' + ' | '.join(label for label, _ in columns) + ' |\n')
                fp.write('|' + '|'.join('---' for _ in columns) + '|\n')
                if not group:
                    fp.write('| ' + ' | '.join(['（无）'] + [''] * (len(columns) - 1)) + ' |\n\n')
                    continue
                for v in group:
                    cells = []
                    for _, key in columns:
                        if key == 'id':
                            prefix = '🆕 ' if v['new'] else ''
                            cells.append(f"{prefix}[{v['id']}]({BASE}/Defect.aspx?ID={v['id']})")
                        elif key in ('synopsis', 'latest'):
                            cells.append(str(v[key])[:60])
                        else:
                            cells.append(str(v[key]))
                    fp.write('| ' + ' | '.join(cells) + ' |\n')
                fp.write('\n')
        # --- HTML 简报（浏览器查看，自包含样式，除外链无依赖）---
        def esc(s):
            return H.escape(s, quote=True)
        def html_table(group, columns):
            header = '<tr>' + ''.join(f'<th>{esc(label)}</th>' for label, _ in columns) + '</tr>'
            if not group:
                return header + f'<tr><td colspan="{len(columns)}">（无）</td></tr>'
            body = []
            for v in group:
                cells = []
                for _, key in columns:
                    if key == 'id':
                        new = ' <span class=tagnew>NEW</span>' if v['new'] else ''
                        cells.append(f"<a href='{BASE}/Defect.aspx?ID={v['id']}'>{esc(v['id'])}</a>{new}")
                    elif key == 'synopsis':
                        cells.append(esc(v[key][:90]))
                    else:
                        cells.append(esc(v[key]))
                row_class = ' class=new' if v['new'] else ''
                body.append('<tr{}>{}</tr>'.format(
                    row_class, ''.join(f'<td>{cell}</td>' for cell in cells)))
            return header + ''.join(body)

        html_sections = ''.join(
            f'<h2>{esc(title)}（{len(group)}）</h2><table>{html_table(group, columns)}</table>'
            for title, group, columns in sections)
        with open(hf, 'w', encoding='utf-8') as fp:
            fp.write(f"""<!DOCTYPE html><html lang="zh"><head><meta charset="utf-8">
<title>{rpt}</title><style>
body{{font-family:system-ui,sans-serif;margin:24px;color:#222}}
h1{{font-size:1.3em}} .sum{{background:#f5f7fa;padding:10px 14px;border-radius:8px;margin:12px 0}}
table{{border-collapse:collapse;width:100%;margin:10px 0;font-size:0.92em}}
td,th{{border:1px solid #d8dde3;padding:5px 8px;text-align:left;vertical-align:top}}
th{{background:#eef1f5}} tr.new td{{background:#fff8e1}}
.tagnew{{background:#e53935;color:#fff;font-size:0.75em;padding:1px 5px;border-radius:3px;margin-left:4px}}
a{{color:#1565c0;text-decoration:none}} h2{{border-bottom:1px solid #ccc;padding-bottom:4px;margin-top:22px}}
</style></head><body>
<h1>{rpt}</h1>
<div class=sum>更新日期: <b>{today}</b>；总相关 <b>{len(rows)}</b> 条（新增相关 <b>{sum(1 for v in rows if v['new'])}</b>）<br>
本人待处理 <b>{len(need_action)}</b>；已完结 <b>{len(completed)}</b>；已回复 <b>{len(answered)}</b>；其他 Owner <b>{len(other_owner)}</b>；其他未完结/待分类 <b>{len(other_pending)}</b><br>
过滤口径：owner ∪ replied ∪ headline({esc(a.headline)})</div>
{html_sections}
</body></html>""")
        print(f'简报: {bf}\n      {hf}')
        # stdout 尾部输出机器可读概览（技能消费）
        print('BRIEF_JSON=' + json.dumps({'date': today, 'total': len(rows),
              'need_action': len(need_action), 'completed': len(completed),
              'answered': len(answered), 'other_owner': len(other_owner),
              'other_pending': len(other_pending), 'new': sum(1 for v in rows if v['new']),
              'brief': bf, 'html': hf, 'ids_action': [v['id'] for v in need_action]},
              ensure_ascii=False))

if __name__ == '__main__':
    main()
