# -*- coding: utf-8 -*-
"""狼人杀法官工具 · 界面回归（Playwright + 系统 Edge）"""
import http.server
import json
import os
import socketserver
import sys
import threading

from playwright.sync_api import sync_playwright

ROOT = os.path.normpath(os.path.join(os.path.dirname(os.path.abspath(__file__)), '..'))
PORT = 8791
FAILS = []


def check(name, ok, extra=''):
    print(('  PASS  ' if ok else '  FAIL  ') + name + (('  ' + str(extra)) if extra else ''))
    if not ok:
        FAILS.append(name + ' ' + str(extra))


class Handler(http.server.SimpleHTTPRequestHandler):
    def __init__(self, *a, **kw):
        super().__init__(*a, directory=ROOT, **kw)

    def log_message(self, *a):
        pass


def serve():
    socketserver.TCPServer.allow_reuse_address = True
    with socketserver.TCPServer(('127.0.0.1', PORT), Handler) as httpd:
        httpd.serve_forever()


def main():
    threading.Thread(target=serve, daemon=True).start()

    with sync_playwright() as p:
        browser = p.chromium.launch(channel='msedge', headless=True)
        ctx = browser.new_context(viewport={'width': 820, 'height': 1180},
                                  device_scale_factor=1)
        page = ctx.new_page()
        errs = []
        page.on('console', lambda m: errs.append(m.text) if m.type == 'error' else None)
        page.on('pageerror', lambda e: errs.append('pageerror: ' + str(e)))

        page.goto('http://127.0.0.1:%d/index.html' % PORT)
        page.wait_for_timeout(400)

        # ---------- 1. 版型顺序 ----------
        names = page.eval_on_selector_all('#boardList .bn', 'els => els.map(e => e.textContent)')
        expect = ['7人生还者', '8人诸神黄昏', '9人预女骑', '9人标准场', '9人熊女猎',
                  '9人狼王守卫', '10人隐狼骑士', '10人暗恋者', '10人唯邻是从',
                  '10人无目之夜', '10人狼王九尾狐', '12人标准场']
        check('版型顺序', names == expect, names)

        page.click('#btnStart')
        page.wait_for_timeout(200)
        names2 = page.eval_on_selector_all('#boardList .bn', 'els => els.map(e => e.textContent)')
        check('选择版型页 12 项', names2 == expect, len(names2))

        # ---------- 2. 开局只有 NIGHT I ----------
        page.click('.board[data-bid="b7p"]')
        page.wait_for_timeout(300)
        labels = page.eval_on_selector_all('#infoList .irow .lab b', 'els => els.map(e => e.textContent)')
        check('开局只有 NIGHT I', labels == ['NIGHT I'], labels)
        addtxt = page.text_content('#btnAddTxt').strip()
        check('按钮=新增一昼', addtxt == '新增一昼', addtxt)
        pnum = page.text_content('#gameKind').strip()
        check('7 人局', pnum == '7 PLAYERS', pnum)

        # ---------- 3. 新增一夜一昼（一次一格） ----------
        page.click('#btnAdd')
        page.wait_for_timeout(150)
        labels = page.eval_on_selector_all('#infoList .irow .lab b', 'els => els.map(e => e.textContent)')
        check('补昼后 NIGHT I + DAY I', labels == ['NIGHT I', 'DAY I'], labels)
        addtxt = page.text_content('#btnAddTxt').strip()
        check('按钮=新增一夜', addtxt == '新增一夜', addtxt)
        page.click('#btnAdd')
        page.wait_for_timeout(150)
        labels = page.eval_on_selector_all('#infoList .irow .lab b', 'els => els.map(e => e.textContent)')
        check('再补= NIGHT II', labels == ['NIGHT I', 'DAY I', 'NIGHT II'], labels)

        # ---------- 4. 信息行内换行（不横向挤） ----------
        # 用点击方式放入：先选库中方块，再点行；放 7 个看是否换行加高
        for v in ['狼', '白', '预', '女', '猎', '守', '民']:
            page.click('#idBank .tile[data-v="%s"]' % v)
            page.click('#infoList .irow[data-i="0"] .slots')
        page.wait_for_timeout(200)

        # ---------- 5. 返回 → 暂存弹窗 ----------
        page.click('#btnBack')
        page.wait_for_timeout(200)
        dlg = page.text_content('#dlgText').strip()
        check('返回弹窗文案', dlg == '是否暂存游戏？', dlg)
        check('弹窗可见', page.is_visible('#dlgMask.on'))
        page.click('#dlgYes')
        page.wait_for_timeout(300)
        check('回到选择版型页', page.eval_on_selector('#screen-boards', 'e => e.classList.contains("active")'))
        has_resume = page.query_selector('.board[data-bid="b7p"] .resume') is not None
        check('该版型出现继续游戏', has_resume)

        # ---------- 6. 继续游戏恢复 ----------
        page.click('.board[data-bid="b7p"] .resume')
        page.wait_for_timeout(300)
        labels = page.eval_on_selector_all('#infoList .irow .lab b', 'els => els.map(e => e.textContent)')
        check('恢复后昼夜记录完整', labels == ['NIGHT I', 'DAY I', 'NIGHT II'], labels)
        tiles = page.eval_on_selector_all('#infoList .irow[data-i="0"] .tile', 'els => els.length')
        check('恢复后方块保留', tiles == 7, tiles)

        # ---------- 7. 返回 → 选否 = 销毁 ----------
        page.click('#btnBack')
        page.wait_for_timeout(200)
        page.click('#dlgNo')
        page.wait_for_timeout(300)
        check('选否后仍在选择版型页', page.eval_on_selector('#screen-boards', 'e => e.classList.contains("active")'))
        check('选否后继续游戏消失', page.query_selector('.board[data-bid="b7p"] .resume') is None)

        # ---------- 8. 清空数据 ----------
        page.click('.board[data-bid="b7p"]')
        page.wait_for_timeout(250)
        for v in ['狼', '白']:
            page.click('#idBank .tile[data-v="%s"]' % v)
            page.click('#infoList .irow[data-i="0"] .slots')
        page.wait_for_timeout(150)
        before = page.eval_on_selector_all('#infoList .irow[data-i="0"] .tile', 'els => els.length')
        check('清空前有方块', before == 2, before)
        page.click('#btnClearData')
        page.wait_for_timeout(200)
        check('清空弹窗文案', page.text_content('#dlgText').strip() == '⚠️ 是否清空所有数据？',
              page.text_content('#dlgText').strip())
        page.click('#dlgYes')
        page.wait_for_timeout(250)
        after = page.eval_on_selector_all('#infoList .irow[data-i="0"] .tile', 'els => els.length')
        labels = page.eval_on_selector_all('#infoList .irow .lab b', 'els => els.map(e => e.textContent)')
        check('清空后无方块', after == 0, after)
        check('清空后只剩 NIGHT I', labels == ['NIGHT I'], labels)

        # ---------- 9. 主题切换 ----------
        page.click('#btnBack')
        page.wait_for_timeout(200)
        page.click('#dlgNo')
        page.wait_for_timeout(250)
        page.click('#btnBoardsBack')
        page.wait_for_timeout(200)
        page.click('#btnSettings')
        page.wait_for_timeout(200)
        page.click('#themeSeg [data-theme="dark"]')
        page.wait_for_timeout(200)
        th = page.eval_on_selector('html', 'e => e.getAttribute("data-theme")')
        bg = page.eval_on_selector('body', 'e => getComputedStyle(e).backgroundColor')
        fg = page.eval_on_selector('body', 'e => getComputedStyle(e).color')
        check('切深色 data-theme', th == 'dark', th)
        check('深色背景变暗', bg in ('rgb(19, 19, 19)', 'rgba(0, 0, 0, 0)'), bg)
        check('深色文字变亮', fg == 'rgb(236, 236, 236)', fg)
        page.click('#themeSeg [data-theme="light"]')
        page.wait_for_timeout(150)
        check('切浅色', page.eval_on_selector('html', 'e => e.getAttribute("data-theme")') == 'light')
        page.click('#themeSeg [data-theme="system"]')
        page.wait_for_timeout(150)
        check('切跟随系统', page.eval_on_selector('html', 'e => e.getAttribute("data-theme")') in ('light', 'dark'))
        page.screenshot(path=os.path.join(ROOT, '_test_settings.png'))
        # 关面板前切到深色，拍一张深色游戏页
        page.click('#themeSeg [data-theme="dark"]')
        page.wait_for_timeout(150)
        page.click('#btnCloseSheet')
        page.wait_for_timeout(150)
        page.click('#btnStart')
        page.wait_for_timeout(150)
        page.click('.board[data-bid="b8p"]')
        page.wait_for_timeout(300)
        page.screenshot(path=os.path.join(ROOT, '_test_game_dark.png'))
        labels = page.eval_on_selector_all('#idBank .tile', 'els => els.map(e => e.textContent)')
        check('8人诸神黄昏身份', labels == ['狼王', '白狼王', '恶灵骑士', '预言家', '女巫', '猎人', '守卫', '白痴'], labels)

        # ---------- 9.5 信息行换行（手机宽度下塞满方块，不能横向挤没） ----------
        page.click('#btnBack')
        page.wait_for_timeout(200)
        page.click('#dlgNo')
        page.wait_for_timeout(250)
        page.set_viewport_size({'width': 390, 'height': 844})
        page.click('.board[data-bid="b12p"]')
        page.wait_for_timeout(300)
        for k in range(1, 13):
            page.click('#numBank .tile[data-v="%d"]' % k)
            page.click('#infoList .irow[data-i="0"] .slots')
        for v in ['狼', '民', '预']:
            page.click('#idBank .tile[data-v="%s"]' % v)
            page.click('#infoList .irow[data-i="0"] .slots')
        page.wait_for_timeout(250)
        row = page.eval_on_selector('#infoList .irow[data-i="0"]',
                                    'e => ({h: Math.round(e.getBoundingClientRect().height), '
                                    'sw: e.querySelector(".slots").scrollWidth, '
                                    'cw: e.querySelector(".slots").clientWidth, '
                                    'n: e.querySelectorAll(".tile").length})')
        check('手机宽度下 15 个方块全部放入', row['n'] == 15, row)
        check('信息行换行加高', row['h'] > 70, row)
        check('信息行不横向溢出', row['sw'] <= row['cw'] + 2, row)
        page.screenshot(path=os.path.join(ROOT, '_test_wrap.png'))

        # ---------- 10. 无脚本错误 ----------
        check('无 console 错误', not errs, errs[:3])

        browser.close()

    print('\n结果：%s' % ('全部通过' if not FAILS else '失败 %d 项' % len(FAILS)))
    for f in FAILS:
        print(' -', f)
    sys.exit(1 if FAILS else 0)


if __name__ == '__main__':
    main()
