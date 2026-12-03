// ============================================================================
// 01_login_and_list.js — 已登录浏览器的只读列表提取
// ============================================================================
// 调用方式：AI 用 read_file 读入本文件 → run_playwright_code（page 指向任意 Track 页，
//           无页面时先 open_browser_page http://ipt-track2/ipCTrack/）。
// 登录由 skill-track-handler/scripts/track_handler.py 统一处理。
// 幂等设计：最多执行两遍。
//   第 1 遍：若已登录 → GET 进列表页，返回 "navigating-to-list"。
//   第 2 遍：已在列表页 → 返回 "ROWS=<n> <json>"（列表全量快照）。
// AI 端落地：python 解析外层 JSON 字符串，把 rows 存 /tmp/track_list_YYYYMMDD.json。
// 只读承诺：无登录凭据、无 Track 写操作。
// ============================================================================
const BASE = 'http://ipt-track2/ipCTrack';

// ---- 第 1 步：登录态检查 ----
if (document.querySelector('[name="txtUserID"]') && location.href.indexOf('Default.aspx') >= 0) {
  throw new Error('Login required: use skill-track-handler/scripts/track_handler.py; credentials are not embedded here.');
} else if (location.href.indexOf('DefectList.aspx') < 0) {
  // 已登录但不在列表页：GET 直达列表（已登录态可行，实测）
  location.href = BASE + '/DefectList.aspx?cmdAction=List';
  'navigating-to-list';         // 结束本次调用，重跑本文件继续
} else {
  // ---- 第 2 步：在列表页，提取全量记录 ----
  const rows = [];
  document.querySelectorAll('tr').forEach(tr => {
    const cells = Array.from(tr.cells).map(c => c.innerText.replace(/\s+/g, ' ').trim());
    if (cells.length >= 11 && /^\d{8}\s*$/.test(cells[0] || '')) {
      rows.push({ id: cells[0].trim(), status: cells[1], priority: cells[2], open: cells[3],
                  owner: cells[4], cls: cells[5], synopsis: cells[6], t1: cells[7], t2: cells[8],
                  t3: cells[9], last: cells[10] });
    }
  });
  // 页头总数校验提示：innerText 中 "Page 1 of 1"；记录总数以 ROWS 为准
  'ROWS=' + rows.length + ' ' + JSON.stringify(rows);
}
