import html, json, zipfile, tempfile
from pathlib import Path

def report_data(store, rid):
    run=store.get(rid)
    if not run: return None
    return {"run":run,"events":list(reversed(store.events(rid))),"metrics":store.samples(rid),"issues":store.issues(rid),
            "note":"未检测到崩溃不代表不存在缺陷；操作成功表示自动化调用完成，不表示业务正确。"}

def make_html(data):
    esc=lambda x:html.escape(str(x if x is not None else "—"))
    r=data["run"]
    def img(name):
        if not name: return '<span class="muted">未获得截图</span>'
        return '<a href="evidence/'+esc(name)+'"><img src="evidence/'+esc(name)+'" loading="lazy"></a>'
    def row(e):
        return f'<tr><td>{e["seq"]}</td><td>{esc(e["time"])}</td><td>{esc(e["action"])}</td><td>{esc(e.get("target"))}</td><td>{esc(e["status"])}</td><td>{esc(e["detail"])}</td><td>{img(e.get("before"))}{img(e.get("after"))}</td></tr>'
    issue_html="".join(f'<article><h3>{esc(i["id"])} · {esc(i["title"])} ({i["count"]} 次)</h3><p>事件 {i["event_seq"]} · {"确认崩溃" if i["confirmed"] else "疑似异常"}</p><pre>{esc(i["detail"])}</pre>{img(i.get("before"))}{img(i.get("after"))}</article>' for i in data["issues"]) or '<p>本次记录中未发现崩溃或疑似异常。</p>'
    return f"""<!doctype html><html lang="zh-CN"><meta charset="utf-8"><title>AutoTest 测试报告</title><style>
    body{{font:15px system-ui,Microsoft YaHei,sans-serif;color:#182638;background:#f4f7fb;margin:32px}}main{{max-width:1250px;margin:auto}}section,article{{background:white;padding:20px;border-radius:12px;margin:15px 0;border:1px solid #e1e6ee}}table{{border-collapse:collapse;width:100%;font-size:13px}}td,th{{padding:10px;border-bottom:1px solid #ddd;text-align:left;vertical-align:top}}img{{width:125px;max-height:100px;object-fit:contain;border:1px solid #ddd;margin:4px}}pre{{white-space:pre-wrap;overflow-wrap:anywhere;background:#f1f4f8;padding:14px}}.muted{{color:#65768b}}h1{{color:#19365b}}</style>
    <main><h1>AutoTest · 桌面软件测试报告</h1><p>{esc(r['target'])} · {esc(r['created'])} · {esc(r['status'])}</p>
    <section><h2>测试概览</h2><p>轮次 {r['rounds_finished']}/{r['config']['rounds']} · 操作 {r['attempted']}/{r['total']} · 成功 {r['ok']} · 失败 {r['failed']} · 跳过 {r['skipped']} · 确认崩溃 {r['confirmed']} · 疑似异常 {r['suspected']} · 时长 {r['elapsed']} 秒</p><p>{esc(r['message'])}</p><pre>{esc(json.dumps(r['config'],ensure_ascii=False,indent=2))}</pre><p>{esc(data['note'])}</p></section>
    <section><h2>Bug 与疑似异常</h2>{issue_html}</section>
    <section><h2>全部事件（{len(data['events'])}）</h2><table><thead><tr><th>编号</th><th>时间</th><th>动作</th><th>目标</th><th>状态</th><th>详情</th><th>截图（前 / 后）</th></tr></thead><tbody>{''.join(row(e) for e in data['events'])}</tbody></table></section><p>完整监测采样及机器可读数据见 report.json。</p></main></html>"""

def make_zip(store,rid,data):
    stream=tempfile.SpooledTemporaryFile(max_size=8*1024*1024,mode='w+b')
    with zipfile.ZipFile(stream,"w",zipfile.ZIP_DEFLATED) as z:
        z.writestr("report.html",make_html(data))
        z.writestr("report.json",json.dumps(data,ensure_ascii=False,indent=2))
        evidence=store.root/"evidence"/rid
        if evidence.is_dir():
            for p in evidence.iterdir():
                if p.is_file() and p.suffix in (".png",".log"): z.write(p,"evidence/"+p.name)
    stream.seek(0); return stream
