// ============================================================================
// 02_fetch_details.js — IPT Track 全量详情扫描（评论历史提取，GET-only）
// ============================================================================
// 调用方式：先跑 01_login_and_list.js 确认已登录；再 read_file 本文件 →
//           run_playwright_code（timeoutMs 建议 900000）。
// 行为：打开列表页读记录总数 N → 逐条 GET DefectMain.aspx?cmdAction=ToForm&Bookmark=k
//       （重定向到只读 DefectForm，无编辑锁），读表单 value：
//       ctlDefectID / ctlStatus / ctlAssignTo / ctlComments（评论历史全文）。
// 返回：'DATA=<json>'（bk/id/status/owner/headers/authors）；105 条约 35KB，若被工具
//       落盘到 chat-session-resources 的 content.txt，由 python 按外层 JSON 解码提取。
//       一次调用扫完全部记录（实测 105 条约 1 分钟），无需分块重复调用。
// 落地：python 解析后存 /tmp/track_det_<日期>.json（单文件数组）。
// 只读承诺：纯 GET，不提交任何表单。
//
// 【统计口径备注】headers 为评论头 "MM/DD/YYYY HH:MM:SS Name:>"（最新在顶），
// authors 为其对应作者序列；主集合匹配由 build_track_report.py 按人名判断。
// ============================================================================
const BASE = 'http://ipt-track2/ipCTrack';

// ---- 先读列表页取总数 ----
await page.goto(BASE + '/DefectList.aspx?cmdAction=List', { waitUntil: 'domcontentloaded', timeout: 20000 });
await page.waitForTimeout(400);
const total = await page.evaluate(() => {
  const m = document.body.innerText.match(/of\s+(\d+)/);
  return m ? parseInt(m[1], 10) : 0;
});
if (!total) { 'FAIL: empty list — 请先跑 01_login_and_list.js 恢复登录/列表'; }

// ---- 逐条扫描详情 ----
const results = [];
const errs = [];
for (let k = 1; k <= total; k++) {
  try {
    await page.goto(BASE + '/DefectMain.aspx?cmdAction=ToForm&Bookmark=' + k,
                    { waitUntil: 'domcontentloaded', timeout: 20000 });
    await page.waitForTimeout(180);
    const rec = await page.evaluate(() => {
      const val = (n) => { const el = document.querySelector('[name="' + n + '"]'); return el ? (el.value || '') : ''; };
      const cmt = val('ctlComments');   // 评论历史就在 ctlComments.value（innerText 读不到）
      const headers = (cmt.match(/\d{2}\/\d{2}\/\d{4} \d{2}:\d{2}:\d{2} [^:>]{1,40}:>/g) || []);
      const authors = headers.map(h => h.replace(/.*\d{2}:\d{2}:\d{2} /, '').replace(/:>\s*$/, '').trim());
      return { id: val('ctlDefectID'), status: val('ctlStatus'), owner: val('ctlAssignTo'), headers, authors };
    });
    rec.bk = k;
    results.push(rec);
  } catch (e) { errs.push({ k, e: String(e).slice(0, 60) }); }
}
// 校验提示 + 数据（AI 端验证 results.length === total 且 id 有序无重复）
'n=' + results.length + ' total=' + total + ' withCmt=' + results.filter(r => r.headers.length).length +
  ' errs=' + JSON.stringify(errs) + ' DATA=' + JSON.stringify(results);
