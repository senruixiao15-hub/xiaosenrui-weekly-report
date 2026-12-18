"""Summarize the most recent published report. No network unless --send is used."""
import base64
import hashlib
import hmac
import http.client
import json
import os
import re
import sys
import time
from datetime import date
from html.parser import HTMLParser
from pathlib import Path
from urllib.parse import parse_qs, urlencode, urlsplit

BOARD = 'https://xiaosenrui-weekly-report.streamlit.app/'
REPORT = Path(__file__).with_name('weekly-report.html')


class Reports(HTMLParser):
    def __init__(self, html):
        super().__init__()
        self.items = {}
        self.delivery = {}
        self.groups = self.row = self.capture = None
        self.feed(html)
        self.close()

    def handle_starttag(self, tag, attrs):
        if tag == 'article':
            key = date.fromisoformat(dict(attrs)['data-date'])
            if key in self.items:
                raise ValueError('报告日期重复')
            self.delivery[key] = dict(attrs).get('data-notify', 'auto')
            self.groups = self.items[key] = []
        elif self.groups is not None:
            if tag == 'section':
                self.groups.append({'name': '', 'rows': []})
            if tag == 'tr':
                self.row = []
            if tag in ('h3', 'td', 'th'):
                self.capture = []
            if tag in ('br', 'div') and self.capture is not None:
                self.capture.append(' ')

    def handle_data(self, data):
        if self.capture is not None:
            self.capture.append(data)

    def handle_endtag(self, tag):
        if self.groups is None:
            return
        if tag == 'article':
            self.groups = None
        elif tag in ('h3', 'td', 'th') and self.capture is not None:
            value = ' '.join(''.join(self.capture).split())
            self.capture = None
            if tag == 'h3':
                if self.groups and not self.groups[-1]['name']:
                    self.groups[-1]['name'] = re.sub(r'^\d{2}\s*', '', value)
            elif self.row is not None:
                self.row.append(value)
        elif tag == 'tr':
            if len(self.row) == 4 and self.row[0] != '事项':
                self.groups[-1]['rows'].append(self.row)
            self.row = None


def excerpt(value, limit):
    value = re.sub(r'https?://\S+', '', value)
    value = re.sub(r'[<>@#*\[\]`]', '', value).strip(' 。；')
    if len(value) <= limit:
        return value
    cut = max(value.rfind(sep, 0, limit) for sep in '。；，')
    return value[:cut if cut >= limit // 2 else limit].rstrip() + '…'


def summary(current, previous=None):
    report = Reports(current)
    periods = report.items
    latest = max(periods)
    if previous is not None:
        before = Reports(previous)
        mode = report.delivery[latest]
        if not before.items or latest < max(before.items) or mode not in ('auto', 'approved'):
            return None
        if latest == max(before.items):
            if mode != 'approved' or before.delivery.get(latest) != 'hold':
                return None
    # A reviewed edition can supply its own exact copy, including for manual previews.
    if report.delivery[latest] in ('hold', 'approved'):
        path = REPORT.with_name(f'notice-{latest}.md')
        if not path.is_file():
            if previous is not None:
                raise ValueError('尚无已核对的消息文案')
        else:
            copy = path.read_text(encoding='utf-8').strip()
            title = copy.splitlines()[0].lstrip('# ').strip()
            text = copy + f'\n\n[查看完整周报看板]({BOARD}?date={latest})'
            return {'msgtype':'markdown', 'markdown':{'title':title, 'text':text}, 'at':{'isAtAll':False}}
    title = f'市场品牌周报｜{latest:%Y.%m.%d}'
    blocks = ['### ' + title]
    for group in periods[latest]:
        rows = group['rows']
        if not rows:
            continue
        points = []
        for name, result, progress, action in rows:
            line = excerpt(name, 18) + '：' + excerpt(result, 42)
            if re.search('超支|延期|暂缓|待确认|待纠正|延迟', progress):
                line += '；' + excerpt(progress, 22)
            points.append(line)
        blocks.append('**' + excerpt(group['name'], 35) + '**\n\n- ' + '\n- '.join(points))
    if len(blocks) == 1:
        raise ValueError('没有可发送的事项')
    text = '\n\n'.join(blocks)
    if len(text.encode()) > 3500:
        text = text.encode()[:3450].decode('utf-8', 'ignore').rsplit('\n', 1)[0] + '\n\n更多内容见看板。'
    return {'msgtype':'markdown', 'markdown':{'title':title, 'text':text + '\n\n[查看完整周报看板](' + BOARD + ')'},
            'at': {'isAtAll': False}}


def send(payload):
    raw = os.environ.get('DINGTALK_WEBHOOK', '').strip()
    if not raw:
        sys.exit('请先设置 DINGTALK_WEBHOOK。')
    url = urlsplit(raw)
    token = parse_qs(url.query).get('access_token', [''])[0]
    if url.scheme != 'https' or url.netloc != 'oapi.dingtalk.com' or url.path != '/robot/send' or not token:
        sys.exit('Webhook 必须是钉钉自定义机器人的完整 HTTPS 地址。')
    params = {'access_token': token}
    secret = os.environ.get('DINGTALK_SECRET', '').strip()
    if secret:
        ts = str(int(time.time() * 1000))
        signature = hmac.new(secret.encode(), (ts + '\n' + secret).encode(), hashlib.sha256).digest()
        params.update(timestamp=ts, sign=base64.b64encode(signature).decode())
    conn = http.client.HTTPSConnection('oapi.dingtalk.com', timeout=15)
    try:
        conn.request('POST', '/robot/send?' + urlencode(params), json.dumps(payload, ensure_ascii=False).encode(),
                     {'Content-Type':'application/json; charset=utf-8'})
        response = conn.getresponse()
        result = json.loads(response.read())
        if response.status != 200 or result.get('errcode') != 0:
            code = result.get('errcode')
            sys.exit('钉钉未确认发送，检查关键词、加签或 IP 限制。错误码：' + (str(code) if type(code) is int else '未知'))
    except Exception:
        sys.exit('未能确认发送结果，请先查看群消息，避免重复发送。')
    finally:
        conn.close()
    print('钉钉已确认接收。')


if __name__ == '__main__':
    if sys.argv[1:] == ['--send']:
        if os.environ.get('GITHUB_RUN_ATTEMPT') != '1':
            sys.exit('跳过重复运行。')
        payload = summary(REPORT.read_text(encoding='utf-8'), Path(os.environ['PRIOR_REPORT']).read_text(encoding='utf-8'))
        if payload:
            send(payload)
        else:
            print('本期等待确认或无新增周报，未发送。')
    elif not sys.argv[1:]:
        print(summary(REPORT.read_text(encoding='utf-8'))['markdown']['text'])
    else:
        sys.exit('不支持的参数')
