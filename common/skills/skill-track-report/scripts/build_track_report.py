#!/usr/bin/env python3
# -*- coding: utf-8 -*-
# ============================================================================
# build_track_report.py — IPT Track 缺陷统计报告生成（饼图/柱状图/环形图三件套）
# 用法：
#   python3 build_track_report.py --date 20261112 \
#       --list /tmp/track_list_20261112.json \
#       --details /tmp/track_det_20261112.json
#   （--details 支持 glob，例如 "/tmp/track_det_chunk*.json"，自动按 bk 排序合并）
# 自动完成：并集计算 → 环形+柱状 PNG → 优先级饼图 PNG → HTML → CSV →
#           拷贝 pages/ 与 Downloads/ → 8899 静态服务检查/拉起 → HTTP 200 验证。
# ============================================================================
# 【统计口径备注 — 修改口径只改这里，图表与报告文案自动跟随】
#   Project      : P9500AG7（CNBL 库），全量快照（当前 105 条，逐条扫描详情）
#   主集合(纳入)  : Owner/AssignTo == OWNER_NAME 或 Comments/Answer 回复作者含
#                  OWNER_NAME；按唯一 Defect ID 取并集去重
#   并集公式      : |Owner 集合| + |回复集合| − |交集|
#   完成判定（2026-11-12 二次修订，用户口径）:
#                  FULL_STATUS            → 完成 100%（Fixed/Verified/Closed）
#                  Answered               → 完成 50%（已答复待验证）
#                  Assign 且 Owner≠本人   → 完成 50%（我处理完流转给他人；
#                                            此类理论上应为 Answered，Track 状态
#                                            流转不规范时按 50% 计）
#                  Assign 且 Owner=本人   → 完成 0%（仍在我名下待处理，进展 0）
#                  Open/Pending/Waived    → 完成 0%
#                  折算完成率 = Σ(每条 credit) / 并集总数
#   图表          : 环形图（折算完成率，中心显示 已完成/总数）+ 状态柱状图
#                  （柱子和 = 并集数）+ 优先级饼图（按并集算占比）
#   明细/CSV     : 含 reason(纳入原因)/replyAuthors/replyHeaders/Completed 列
#   交付          : http://127.0.0.1:8899/track-<date>.html 与 .csv
#   历史沿革      : 2026-11-05 主集合口径定型（Answered 不算完成）；
#                  2026-11-12 一修：Answered/Assign 一律 50%；
#                  2026-11-12 二修（现行）：Assign 按 Owner 是否本人区分 50%/0%
# ============================================================================
import argparse, csv, glob, html, json, os, re, shutil, subprocess, sys
from collections import Counter, OrderedDict

# ---------------- 可调配置 ----------------
TRACK_PROJECT = 'P9500AG7'
OWNER_NAME = 'Joshua He'                     # 主集合匹配人
FULL_STATUS = {'Fixed', 'Verified', 'Closed'}   # 完成 100%
HALF_STATUS = {'Answered'}                      # 完成 50%（已答复待验证）
# Assign 特判（2026-11-12 二修）：Owner 已流转为他人 → 50%；Owner 仍是本人 → 0%
OPEN_STATUS = {'Open', 'Pending', 'Waived'}     # 完成 0%
HALF_RATE = 0.5


def credit(r):
    """单条完成度（口径核心）：1.0 / 0.5 / 0.0"""
    s = r['status']
    if s in FULL_STATUS:
        return 1.0
    if s == 'Assign':
        return 0.0 if (r['owner'] or '') == OWNER_NAME else HALF_RATE
    if s in HALF_STATUS:
        return HALF_RATE
    return 0.0


def latest_action(r):
    """最新处理情况（一句话，按状态 + 最新评论人自动推导）
    replyHeaders 最新在顶（格式 MM/DD/YYYY HH:MM:SS Name:>），取首条作最新动作。"""
    s = r['status']
    owner = (r['owner'] or '').strip()
    headers = r.get('replyHeaders') or []
    authors = r.get('replyAuthors') or []
    latest_author = authors[0] if authors else ''
    # 最新动作日期：MM/DD/YYYY → MM-DD
    raw = headers[0][:10] if headers else ''           # e.g. 11/26/2026
    date_s = f'{raw[:2]}-{raw[3:5]}' if len(raw) == 10 and raw[2] == '/' else ''
    me = OWNER_NAME in latest_author
    who_me = '我'
    author_disp = who_me if me else (latest_author or '')

    if s == 'Closed':
        act = f'已关闭（{author_disp}确认）' if author_disp else '已关闭'
    elif s == 'Verified':
        act = '已验证通过'
    elif s == 'Fixed':
        act = '已修复，待验证'
    elif s == 'Answered':
        if me:
            act = f'我已答复，等待 {owner or "对方"} 回复/验证'
        elif latest_author:
            act = f'{latest_author} 已回复，待跟进'
        else:
            act = '已答复，待跟进'
    elif s == 'Assign':
        if owner == OWNER_NAME:
            act = '指派给我，待处理'
        else:
            act = f'已流转 {owner or "他人"}，等待回复'
    elif s == 'Open':
        act = '待分析/待指派'
    elif s == 'Pending':
        act = '挂起中（Pending）'
    elif s == 'Waived':
        act = '已豁免（Waived）'
    else:
        act = s
    return f'{act}（{date_s}）' if date_s else act

PAGES = os.path.expanduser('~/.answer-me-with-html/pages')
DL = '/bmc/joshua/Downloads'
PORT = 8899

# ---------------- 参数 ----------------
ap = argparse.ArgumentParser()
ap.add_argument('--date', default='')                      # YYYYMMDD，默认今天
ap.add_argument('--list', default='')                      # 列表 json（01 脚本产物）
ap.add_argument('--details', default='')                   # 详情 json 或 glob（02 脚本产物）
ap.add_argument('--skip-server', action='store_true')      # 不检查/拉起 8899
args = ap.parse_args()

DATE = args.date or ''.join(__import__('datetime').datetime.now().strftime('%Y%m%d'))
DATE_S = f'{DATE[:4]}-{DATE[4:6]}-{DATE[6:]}'
list_path = args.list or f'/tmp/track_list_{DATE}.json'
det_path = args.details or f'/tmp/track_det_{DATE}.json'

# ---------------- 数据加载 ----------------
lst = json.load(open(list_path, encoding='utf-8'))
det_files = sorted(glob.glob(det_path)) if any(c in det_path for c in '*?[') else [det_path]
det = []
for p in det_files:
    det += json.load(open(p, encoding='utf-8'))
print(f'list={len(lst)} details={len(det)} (files={det_files})')
assert len(det) == len(lst), f'详情数 {len(det)} != 列表数 {len(lst)}，取数不完整'
dmap = {}
for d in det:
    dmap.setdefault(d['id'], d)          # 同 id 首见优先，天然去重
diff = [(l['id'], l['status'], dmap[l['id']]['status'], l['owner'], dmap[l['id']]['owner'])
        for l in lst if l['id'] in dmap and
        (l['status'] != dmap[l['id']]['status'] or l['owner'] != dmap[l['id']]['owner'])]
if diff:
    print('⚠ 双源 Status/Owner 不一致（以详情为准）：', diff[:8])

# ---------------- 主集合并集（口径见头部 CONFIG） ----------------
union = OrderedDict()
for l in lst:
    d = dmap[l['id']]
    o = OWNER_NAME in (d['owner'] or '')
    r = OWNER_NAME in (d['authors'] or [])
    if o or r:
        reason = 'Owner + Reply' if (o and r) else ('Owner' if o else 'Reply')
        union[l['id']] = {'id': l['id'], 'status': d['status'], 'priority': l['priority'],
                          'owner': d['owner'], 'synopsis': l['synopsis'], 'lastChange': l['last'],
                          'reason': reason, 'replyAuthors': list(OrderedDict.fromkeys(d['authors'])),
                          'replyHeaders': d['headers']}
records = list(union.values())
N = len(records)
assert N > 0, '并集为空，检查 OWNER_NAME 与数据'
for r in records:
    r['latest'] = latest_action(r)   # 最新处理情况（CSV/明细表共用）

full = sum(1 for r in records if r['status'] in FULL_STATUS)
half = sum(1 for r in records if r['status'] in HALF_STATUS or
           (r['status'] == 'Assign' and (r['owner'] or '') != OWNER_NAME))
assign_me = [r['id'] for r in records if r['status'] == 'Assign' and (r['owner'] or '') == OWNER_NAME]
none = sum(1 for r in records if credit(r) == 0.0)
eff = sum(credit(r) for r in records)
rate = 100.0 * eff / N
eff_s = f'{eff:.1f}'.rstrip('0').rstrip('.')
st = Counter(r['status'] for r in records)
pr = Counter(r['priority'] for r in records)
owner_n = sum(1 for r in records if r['reason'] != 'Reply')
reply_n = sum(1 for r in records if r['reason'] != 'Owner')
both_n = sum(1 for r in records if r['reason'] == 'Owner + Reply')
TRACK_TOTAL = len(lst)

# ---------------- CSV ----------------
csv_name = f'track-{TRACK_PROJECT}-host-bmc-joshua-{DATE}.csv'
csv_path = os.path.join(DL, csv_name)
with open(csv_path, 'w', newline='', encoding='utf-8-sig') as f:
    w = csv.writer(f)
    w.writerow(['id', 'status', 'priority', 'owner', 'synopsis', 'lastChange',
                'reason', 'replyAuthors', 'replyHeaders', 'Completed', 'LatestAction'])
    for r in records:
        comp = {1.0: 'Yes', 0.5: 'Half'}.get(credit(r), 'No')
        w.writerow([r['id'], r['status'], r['priority'], r['owner'], r['synopsis'], r['lastChange'],
                    r['reason'], ';'.join(r['replyAuthors']), ' | '.join(r['replyHeaders']), comp,
                    r['latest']])

# ---------------- 图表 ----------------
import matplotlib
matplotlib.use('Agg')
from matplotlib import font_manager, pyplot as plt

font = None
for cand in ['Noto Sans CJK SC', 'WenQuanYi Zen Hei', 'Droid Sans Fallback', 'Noto Sans CJK TC']:
    hits = [f for f in font_manager.fontManager.ttflist if cand.lower() in f.name.lower()]
    if hits:
        font = hits[0].name
        break
if font:
    plt.rcParams['font.family'] = font
plt.rcParams['axes.unicode_minus'] = False

INK = '#2b3a42'; MUT = '#6b7a82'; LINE = '#dce4e8'; BG = '#ffffff'
GREEN = '#2f9e77'; BLUE = '#3178a5'; GOLD = '#e2ac42'; GRAY = '#8d99a5'; RED = '#cd6b63'
OV = f'track-{DATE}-overview.png'; PV = f'track-{DATE}-priority.png'

# --- overview: 环形（折算完成率）+ 状态柱状 ---
fig = plt.figure(figsize=(16, 8), dpi=100, facecolor=BG)
fig.text(0.042, 0.93, f'{TRACK_PROJECT} Host BMC · 完成概览', fontsize=24, fontweight='bold', color=INK)
fig.text(0.042, 0.875, f'{DATE_S} | Owner {OWNER_NAME} 或回复作者 {OWNER_NAME} | 唯一 ID {N} 条', fontsize=13, color=MUT)

axd = fig.add_axes([0.05, 0.16, 0.38, 0.60])
wedges, _ = axd.pie([rate / 100.0, 1 - rate / 100.0], startangle=90, counterclock=False,
                    colors=[GREEN, '#e4e7ea'],
                    wedgeprops=dict(width=0.28, edgecolor=BG, linewidth=2))
axd.text(0, 0.10, f'{rate:.1f}%', ha='center', va='center', fontsize=42, fontweight='bold', color=INK)
axd.text(0, -0.22, f'折算已完成 {eff_s} / {N}', ha='center', va='center',
         fontsize=17, color=INK)
axd.set_title('完成率（折算）', fontsize=17, color=INK, pad=14)
fig.text(0.055, 0.205, f'已完成(满) {full} 条', fontsize=14, color=GREEN)
fig.text(0.055, 0.155, f'半完成(50%) {half} 条', fontsize=14, color=GOLD)
fig.text(0.055, 0.105, f'未完成 {none} 条', fontsize=14, color=MUT)
fig.text(0.042, 0.045, '完成口径：Fixed/Verified/Closed 计 1；Answered、Assign(已流转他人) 计 0.5；Assign(本人名下) 计 0；其余计 0。',
         fontsize=13, color=MUT)

order = ['Fixed', 'Verified', 'Closed', 'Answered', 'Assign']
colors = {'Fixed': GREEN, 'Verified': GREEN, 'Closed': BLUE, 'Answered': GOLD, 'Assign': GRAY}
vals = [st.get(s, 0) for s in order]
axb = fig.add_axes([0.52, 0.13, 0.42, 0.62])
axb.barh(range(len(order)), vals, color=[colors[s] for s in order], height=0.62)
axb.set_yticks(range(len(order)))
axb.set_yticklabels(order, fontsize=15, color=INK)
axb.invert_yaxis()
axb.set_title('状态分布', fontsize=17, color=INK, pad=14)
axb.set_xlabel('缺陷数（条）', fontsize=13, color=MUT)
axb.set_xlim(0, max(vals + [1]) + 1.2)
for i, v in enumerate(vals):
    axb.text(v + 0.12, i, str(v), va='center', fontsize=15, color=INK, fontweight='bold')
axb.spines[['top', 'right', 'left']].set_visible(False)
axb.tick_params(left=False, labelsize=13, colors=MUT)
axb.xaxis.grid(True, color=LINE, linewidth=0.8)
axb.set_axisbelow(True)
fig.savefig(os.path.join(PAGES, OV), facecolor=BG)
plt.close(fig)

# --- priority pie ---
fig = plt.figure(figsize=(16, 9), dpi=100, facecolor=BG)
fig.text(0.042, 0.93, f'{TRACK_PROJECT} Host BMC · 优先级分布', fontsize=24, fontweight='bold', color=INK)
fig.text(0.042, 0.875, f'{DATE_S} | Owner {OWNER_NAME} 或回复作者 {OWNER_NAME} | 唯一 ID {N} 条', fontsize=13, color=MUT)
labels = ['High', 'Medium', 'Low']
vals = [pr.get(s, 0) for s in labels if pr.get(s, 0)]
lab = [s for s in labels if pr.get(s, 0)]
pc = {'High': RED, 'Medium': GOLD, 'Low': BLUE}
axp = fig.add_axes([0.10, 0.10, 0.45, 0.68])
autopct = lambda p: f'{p:.1f}%' if p >= 8 else ''
axp.pie(vals, labels=None, colors=[pc[s] for s in lab], startangle=90,
        counterclock=False, wedgeprops=dict(edgecolor=BG, linewidth=2),
        autopct=autopct, pctdistance=0.68, textprops={'fontsize': 18, 'color': INK, 'fontweight': 'bold'})
handles = [plt.Line2D([0], [0], marker='s', color='w', markerfacecolor=pc[s], markersize=16) for s in lab]
axp.legend(handles, [f'{s}  {pr[s]} 条（{100.0 * pr[s] / N:.1f}%）' for s in lab],
           loc='center left', bbox_to_anchor=(1.05, 0.5), frameon=False, fontsize=17)
fig.text(0.042, 0.055, f'分母为当前纳入的 {N} 条缺陷，不是项目总数 {TRACK_TOTAL} 条。', fontsize=13, color=MUT)
fig.savefig(os.path.join(PAGES, PV), facecolor=BG)
plt.close(fig)

# ---------------- HTML ----------------
def chip(status):
    c = {'Fixed': GREEN, 'Verified': GREEN, 'Closed': BLUE, 'Answered': GOLD, 'Assign': GRAY}.get(status, MUT)
    return f'<span style="color:{c};font-weight:600">{html.escape(status)}</span>'

rows_html = []
for r in records:
    cr = credit(r)
    comp = {1.0: 'Yes', 0.5: 'Half'}.get(cr, 'No')
    badge = {1.0: GREEN, 0.5: GOLD}.get(cr, MUT)
    rows_html.append(
        '<tr>' + ''.join(f'<td>{html.escape(str(r[c]))}</td>' for c in ['id', 'priority', 'owner']) +
        f'<td>{chip(r["status"])}</td>' +
        f'<td><a href="http://track.example.invalid/ipCTrack/Defect.aspx?ID={r["id"]}">{r["id"]}</a></td>' +
        f'<td>{html.escape(r["reason"])}</td>' +
        f'<td style="color:{badge};font-weight:600">{comp}</td>' +
        f'<td>{html.escape(r["latest"])}</td>' +
        f'<td class="reply">{html.escape("; ".join(r["replyAuthors"]) or "-")}</td>' +
        f'<td>{html.escape(r["lastChange"])}</td>' +
        f'<td title="{html.escape(r["synopsis"])}">{html.escape(r["synopsis"])[:80]}{"…" if len(r["synopsis"]) > 80 else ""}</td></tr>')

metrics = [('纳入缺陷', f'{N}', '唯一 Defect ID'),
           ('已完成（满）', f'{full}', 'Fixed/Verified/Closed'),
           ('半完成（50%）', f'{half}', 'Answered + Assign(他人)'),
           ('折算完成率', f'{rate:.1f}%', f'Σ完成度 {eff_s} / {N}'),
           ('High', f'{pr.get("High", 0)}', f'项目共 {TRACK_TOTAL} 条')]

html_doc = f'''<!doctype html><html lang="zh"><head><meta charset="utf-8">
<title>{TRACK_PROJECT} Host BMC · Joshua 缺陷报告 | {DATE_S}</title>
<style>
:root {{color-scheme:light;--ink:#263640;--muted:#61717a;--line:#dce4e8;--accent:#147c65}}
* {{box-sizing:border-box}}
body {{margin:0;background:#f7fafb;color:var(--ink);font:15px/1.65 "Noto Sans CJK SC","Microsoft YaHei",sans-serif;letter-spacing:0}}
main {{max-width:1600px;margin:auto;padding:32px}}
h1 {{font-size:28px;margin:0 0 8px}} h2 {{font-size:21px;margin:26px 0 12px}} p {{margin:8px 0}}
.muted {{color:var(--muted)}}
.metrics {{display:grid;grid-template-columns:repeat(5,minmax(0,1fr));gap:20px;border-block:1px solid var(--line);padding:20px 0;margin:24px 0}}
.metric span {{display:block;color:var(--muted)}} .metric strong {{font-size:30px;color:var(--accent)}}
.note {{border-left:4px solid #e1b24f;padding:8px 16px;background:#fff9e9}}
figure {{margin:0}} img {{width:100%;height:auto;display:block}} figcaption {{color:var(--muted);margin-top:8px}}
.table-wrap {{overflow-x:auto;border-block:1px solid var(--line)}}
table {{width:100%;border-collapse:collapse;min-width:1400px;background:white}}
th,td {{text-align:left;vertical-align:top;padding:12px;border-bottom:1px solid var(--line);overflow-wrap:anywhere}}
th {{background:#edf3f5;white-space:nowrap}} td:nth-child(9) {{min-width:230px}} td.reply {{min-width:280px;font-size:13px}}
a {{color:#226b90}} footer {{font-size:12px;overflow-wrap:anywhere;margin-top:24px}}
@media(max-width:700px) {{main {{padding:18px}} h1 {{font-size:23px}} .metrics {{grid-template-columns:repeat(2,minmax(0,1fr))}}}}
</style></head><body><main>
<h1>{TRACK_PROJECT} Host BMC · Joshua 缺陷报告</h1>
<p class="muted">统计日期 {DATE_S} · Project {html.escape(TRACK_PROJECT)}（CNBL）· 快照 {TRACK_TOTAL} 条 · 只读统计，未修改 Track</p>

<h2>统计口径</h2>
<ul>
<li><b>主集合（纳入）：</b>Owner/AssignTo = {html.escape(OWNER_NAME)}，或 Comments/Answer 回复作者含 {html.escape(OWNER_NAME)}；按唯一 Defect ID 取并集去重。Owner 集合 {owner_n} 条 + 回复集合 {reply_n} 条 − 交集 {both_n} 条 = 并集 {N} 条。项目共 {TRACK_TOTAL} 条，快照已扫描 {TRACK_TOTAL} 条。</li>
<li><b>完成判定（2026-11-12 修订）：</b>Fixed / Verified / Closed 计完成（100%）；<b>Answered 计完成 50%</b>（已答复待测试验证）；<b>Assign 且 Owner 已流转给他人计 50%</b>（此类理论上应为 Answered，按状态流转不规范从宽计半）；<b>Assign 且 Owner 仍为 Joshua He 计 0%</b>（仍在本人名下，进展 0，当前 {len(assign_me)} 条：{html.escape(", ".join(assign_me)) if assign_me else "无"}）；Open / Pending / Waived 计 0。折算完成率 = Σ每条完成度 / {N} = {eff_s} / {N} = {rate:.1f}%。</li>
<li>Status/Owner 取 Track 详情实时值并与列表快照双源校验。synopsis 为 Track 原始标题；明细保留纳入原因 reason 与回复作者；Owner 为空按快照原值展示。</li>
<li>未满足上述条件的记录不纳入；本报告不对其产品归属另行推断。本次已只读扫描全部 {TRACK_TOTAL} 条详情，未修改 Track。</li>
</ul>

<div class="metrics">
{''.join(f'<div class="metric"><span>{a}</span><strong>{b}</strong><span>{c}</span></div>' for a, b, c in metrics)}
</div>

<h2>完成率与状态</h2>
<figure><img src="{OV}" alt="折算完成率 {rate:.1f}%：已完成(满) {full}、半完成 {half}；Fixed {st.get("Fixed",0)} · Verified {st.get("Verified",0)} · Closed {st.get("Closed",0)} · Answered {st.get("Answered",0)} · Assign {st.get("Assign",0)}" width="1600" height="800">
<figcaption>Fixed {st.get("Fixed",0)} · Verified {st.get("Verified",0)} · Closed {st.get("Closed",0)} · Answered {st.get("Answered",0)} · Assign {st.get("Assign",0)}；环形图按折算完成率 {rate:.1f}% 渲染（Answered 与 Assign-流转他人 计 50%，Assign-本人名下 计 0%{("，含 " + ", ".join(assign_me)) if assign_me else ""}）。</figcaption></figure>

<h2>优先级</h2>
<figure><img src="{PV}" alt="优先级分布：High {pr.get("High",0)} · Medium {pr.get("Medium",0)} · Low {pr.get("Low",0)}" width="1600" height="900">
<figcaption>High {pr.get("High",0)} · Medium {pr.get("Medium",0)} · Low {pr.get("Low",0)}；百分比分母为纳入的 {N} 条。</figcaption></figure>

<h2>缺陷明细（{N} 条）</h2>
<div class="table-wrap"><table>
<tr><th>ID</th><th>优先级</th><th>Owner</th><th>状态</th><th>Defect ID</th><th>纳入原因</th><th>完成</th><th>最新情况</th><th class="reply">回复作者</th><th>Last Change</th><th>Synopsis</th></tr>
{''.join(rows_html)}
</table></div>

<footer>数据来源：IPT Track (track.example.invalid/ipCTrack) {html.escape(TRACK_PROJECT)} 列表 + 全部详情页只读扫描 ·
统计口径见脚本 build_track_report.py 头部 CONFIG · {DATE_S}</footer>
</main></body></html>'''

html_path = os.path.join(PAGES, f'track-{DATE}.html')
open(html_path, 'w', encoding='utf-8').write(html_doc)
shutil.copy(html_path, os.path.join(DL, f'track-{TRACK_PROJECT}-host-bmc-joshua-{DATE}.html'))
shutil.copy(csv_path, os.path.join(PAGES, f'track-{DATE}.csv'))

# ---------------- 8899 服务检查/拉起 + 验证 ----------------
def http200(url):
    try:
        out = subprocess.run(['curl', '-s', '-o', '/dev/null', '-w', '%{http_code}',
                              '--max-time', '4', url], capture_output=True, text=True).stdout
        return out == '200'
    except Exception:
        return False

if not args.skip_server:
    base_ok = http200(f'http://127.0.0.1:{PORT}/track-{DATE}.html')
    if not base_ok:
        subprocess.Popen(['python3', '-u', '-m', 'http.server', str(PORT), '--bind', '127.0.0.1',
                          '--directory', PAGES],
                         stdout=open('/tmp/http8899.log', 'ab'), stderr=subprocess.STDOUT)
        import time; time.sleep(1.2)

checks = {name: http200(f'http://127.0.0.1:{PORT}/{name}') for name in
          [f'track-{DATE}.html', f'track-{DATE}.csv', OV, PV]}

# ---------------- 一致性校验 ----------------
csv_rows = sum(1 for _ in open(csv_path, encoding='utf-8-sig')) - 1
ok = (csv_rows == N and sum(st.values()) == N and sum(pr.values()) == N
      and len(dmap) >= N and all(checks.values()))
print(f'union={N} full={full} half={half} none(assign_me)={none} assign_me={assign_me} eff={eff_s}/{N} rate={rate:.1f}%')
print(f'status={dict(st)} priority={dict(pr)}')
print(f'csv_rows={csv_rows} (expect {N}); status_sum={sum(st.values())}; priority_sum={sum(pr.values())}')
print('http:', checks)
shutil.copy(csv_path, os.path.join(PAGES, f'track-{DATE}.csv'))
print('HTML: http://127.0.0.1:%d/track-%s.html' % (PORT, DATE))
print('CSV : http://127.0.0.1:%d/track-%s.csv' % (PORT, DATE))
sys.exit(0 if ok else 2)
