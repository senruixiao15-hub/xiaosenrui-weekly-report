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
from datetime import date, timedelta
from html.parser import HTMLParser
from pathlib import Path
from urllib.parse import parse_qs, urlencode, urlsplit

BOARD = 'https://xiaosenrui-weekly-report.streamlit.app/'
REPORT = Path(__file__).with_name('weekly-report.html')


TITLE = 'Siri 工作周报'


def clean(text):
    text = re.sub(r'\[([^]]+)\]\(https?://[^)]+\)', r'\1', str(text or ''))
    text = re.sub(r'https?://\S+|[<>@#*\[\]\x60]', '', text)
    text = ' '.join(text.split()).strip(' 。；')
    return '' if text in ('—', '-', '暂无', '无', '暂无重点待推进事项') else text


class Reports(HTMLParser):
    """Read only report tables and V2 editorial fields, not the hidden source copies."""
    def __init__(self, html):
        super().__init__()
        self.items, self.labels, self.delivery = {}, {}, {}
        self.day = self.group = self.row = self.tag = None
        self.focus, self.editorial = '', {}
        self.feed(html)
        self.close()
        if not self.editorial:
            path = REPORT.with_name('editorial.json')
            if path.exists():
                self.editorial = json.loads(path.read_text(encoding='utf-8'))
        for day, groups in self.items.items():
            for i, group in enumerate(groups):
                key = f'{day}:{i}'
                edits = self.editorial.get('changes', {}).get(key, {})
                seed = self.editorial.get('seed', {}).get(key, {})
                if not group['summary'] and seed.get('source') == re.sub(r'\s+', '', group['source']):
                    group['summary'] = seed['summary']
                if edits.get('rows') and 'summary' not in edits:
                    group['summary'] = ''
                for field in ('plan', 'summary'):
                    if field in edits:
                        group[field] = edits[field]
                for j, row in enumerate(group['rows']):
                    row.update(edits.get('rows', {}).get(f'{key}:{j}', {}))

    def handle_starttag(self, tag, attrs):
        a = dict(attrs)
        if tag == 'article' and 'data-date' in a:
            self.day = date.fromisoformat(a['data-date'])
            if self.day in self.items:
                raise ValueError('报告日期重复')
            self.items[self.day] = []
            self.delivery[self.day] = a.get('data-notify', 'auto')
            self.focus = ''
        elif tag == 'script' and a.get('id') == 'editorial':
            self.tag, self.buf = tag, []
        elif self.day:
            if tag == 'section':
                self.group = dict(name='', rows=[], source='', plan=[], summary=a.get('data-summary', ''),
                                  compare=a.get('data-compare', ''))
                self.items[self.day].append(self.group)
            elif tag == 'tr' and self.group:
                self.row = dict(date=a.get('data-due', ''), task=a.get('data-task', ''),
                                project=a.get('data-project', ''), state='')
                self.cells = []
            elif tag in ('h2', 'h3', 'h4', 'li', 'th', 'td'):
                self.tag, self.buf = tag, []
            elif tag == 'span' and self.row and 'tag' in a.get('class', '').split():
                self.state_start = len(self.buf)
            elif tag == 'a' and self.tag == 'td':
                self.link_start = len(self.buf)
            elif tag in ('div', 'br') and self.tag:
                self.buf.append(' ')

    def handle_data(self, text):
        if self.group:
            self.group['source'] += text
        if self.tag:
            self.buf.append(text)

    def handle_endtag(self, tag):
        if tag == 'a' and hasattr(self,'link_start'):
            if self.row and len(self.cells)==2:
                del self.buf[self.link_start:]
            del self.link_start
        if tag == 'span' and self.row and hasattr(self, 'state_start'):
            self.row['state'] = ''.join(self.buf[self.state_start:]).strip()
            del self.buf[self.state_start:]
            del self.state_start
        if tag == self.tag:
            value = ''.join(self.buf).strip()
            self.tag = None
            if tag == 'script':
                self.editorial = json.loads(value)
            elif tag == 'h2':
                self.labels[self.day] = value
            elif tag == 'h3' and self.group:
                self.group['name'] = re.sub(r'^\d{2}\s*[｜|]?\s*', '', value)
            elif tag == 'h4':
                self.focus = value
            elif tag == 'li' and self.focus:
                for group in self.items[self.day]:
                    if group['name'] == self.focus:
                        group['plan'].append(value)
            elif self.row and tag in ('td', 'th'):
                self.cells.append(value)
        if tag == 'tr' and self.row:
            if len(self.cells) == 4 and self.cells[0] != '事项':
                self.row.update(zip(('name', 'result', 'progress', 'next'), self.cells))
                self.group['rows'].append(self.row)
            self.row = None
        elif tag == 'section':
            self.group = None
        elif tag == 'article':
            self.day = None


def date_range(day, label):
    # Prefer a recorded range. Single-date weekly records use the week containing that date.
    match = re.search(r'(?:(\d{4})年)?(\d{1,2})月(\d{1,2})日\s*[—至–-]\s*(?:(\d{4})年)?(\d{1,2})月(\d{1,2})日', label)
    if match:
        y, m, d, y2, m2, d2 = match.groups()
        start = date(int(y or day.year), int(m), int(d))
        end = date(int(y2 or start.year + (int(m2) < int(m))), int(m2), int(d2))
    else:
        start = day - timedelta(days=day.weekday())
        end = start + timedelta(days=4) if '当周' in label else day
    fmt = '%m.%d' if start.year == end.year else '%Y.%m.%d'
    return start.strftime(fmt) if start == end else start.strftime(fmt) + '–' + end.strftime(fmt)


LATE = re.compile(r'延期|延迟|延后|推迟|顺延|滞后|逾期|晚于(?:原定|预期|计划)|未能按期|未按(?:时|期|计划)|落后于|lagging|delay', re.I)
METRIC = re.compile(r'CPA|ROI|Leads|注册数|转化率|达成率|曝光量|互动量|完成率|目标的|客单价|\d\s*(?:篇|条|位|份|场|人|种)|%', re.I)
WHEN = re.compile(r'\d{1,2}/\d{1,2}|\d{1,2}\s*月\s*(?:\d+\s*日|上旬|中旬|下旬|初|底)|下周[一二三四五六日]?|周[一二三四五六日]|节后|年底|明天')
def parts(text):
    return [s for s in map(clean, re.split(r'[。\n；]', text)) if s]


def compact(text):
    text = re.sub(r'(\d{1,2})\s*月\s*(\d{1,2})\s*日', r'\1/\2', clean(text))
    text = re.sub(r'周[一二三四五六日]（(\d+/\d+)）', r'\1 ', text)
    return re.sub(r'(\d+/\d+)（周[一二三四五六日]）', r'\1', text).strip()



def delayed(text):
    text = re.sub(r'(?:未出现|没有|避免|未发生|无|未见|并未|未|不存在|防止)(?:任何|明显)?(?:延期|延迟|延后|推迟|顺延|滞后|逾期)', '', text)
    text = re.sub(r'(?:延期|延迟)(?:风险|可能|预警|问题已解决)', '', text)
    return bool(LATE.search(text))


def distinct(values):
    result = []
    for v in values:
        if v and not any(v == s or (len(v)>4 and v in s) for s in result):
            result.append(v)
    return result


def concise(text):
    text = compact(text)
    text = re.sub(r'(?<!\d)(\d{1,2}/\d{1,2})(?=[\u4e00-\u9fff])', r'\1 ', text)
    text = re.sub(r'(预计|计划|定于|改至)(?=\d)', r'\1 ', text)
    text = re.sub(r'^(?:本周已|本周已经|目前已)', '已', text)
    text = re.sub(r'，(?:以便|从而|目的是|旨在)[^。]*$', '', text)
    text = re.sub(r'，(?:持续|定期)[^，]+(?:动态|情况)，定期[^。]+$', '', text)
    return text.replace('已经', '已').replace('正在进行', '正在').strip('，。； ')


def comparison(row, names):
    """Join paired results without treating one side's pending task as delivered."""
    a, b = names[:2]
    left = concise(row['result'].removeprefix(a+'：'))
    right = concise(row['progress'].removeprefix(b+'：'))
    plan = concise(row['next'])
    shared = ''
    if left and right.startswith(left) and right[len(left):len(left)+1] in ('', '，', '；'):
        shared = '均' + left
        right = right[len(left):].lstrip('，；')
        left = ''
    else:
        m = re.fullmatch(r'(.+?)和(.+?)均已完成', left)
        if m and right.startswith(m[2]+'已完成'):
            shared = '均已完成'+m[2]
            left = m[1]+'已完成'
            right = right[len(m[2]+'已完成'):].lstrip('，；')
    if right and '下周' in right and right.split('下周')[0].strip() in plan:
        right = ''
    # A comparison can mark a priority. Keep deliverables and pending work;
    # avoid adding routine scheduling to a fully delivered row.
    if row.get('secondary') and not re.search('下周|待|未完成',row['progress']) and not row['task']:
        plan=''
    if plan and not WHEN.search(plan):
        plan = '下周'+plan
    if '合作' in row['name']:
        left=left.replace('合作 Brief',' Brief')
    shared = re.sub(r'^均(.+)已完成$',r'均已完成\1', shared)
    first, second = [re.sub('(?:订阅制|多学科|项目)$','',v) or v for v in (a,b)]
    if first==second:
        first,second=a,b
    plan=re.sub(r'完成(.+?)项目的?\s*合作 Brief，设置自动化合作流程，并通过 (.+?) 筛选、储备达人',
                r'完成\1 Brief，设置自动化流程并筛选、储备达人',plan)
    plan=plan.replace('项目竞品分析','竞品分析')
    return '，'.join(distinct([shared, first+left if left else '', second+right if right else '', plan]))


def matching_plan(row, group):
    action = concise(row['next'])
    if action:
        return action
    # Only attach a separate weekly plan with an unambiguous subject.
    matches = [concise(p) for p in group['plan'] if row['name'] and row['name'] in p]
    if len(matches)==1:
        return matches[0]
    if len(group['rows']) == len(group['plan']) == 1:
        return concise(group['plan'][0])
    return ''


def progress_line(row, group):
    name = clean(row['name'])
    result, state, progress = (concise(row[k]) for k in ('result','state','progress'))
    action = matching_plan(row, group)
    due = compact(row['date'])
    late = delayed('。'.join((result,state,progress,action)))
    if group['compare'] and not late:
        return re.sub(r'^KOL\s*/\s*KOC 合作$', '达人合作',name), comparison(row,group['compare'].split('|')), False
    facts = parts(result) + parts(progress)
    if late:
        if not delayed(result+progress) and delayed(state):
            facts.append(state)
        if due and not WHEN.search('。'.join(facts+[action])):
            action = '，'.join(filter(None,[due, action]))
        body = '，'.join(distinct(facts+[action]))
        if name and action.endswith(name) and action!=name:
            body = body.removesuffix(name).rstrip()
        body=re.sub(r'已选定合作人选，(.+?)假期期间对方回复较慢，合作确认进度晚于预期', r'人选已确定，因\1假期回复较慢，合作确认延期',body)
        return name, body, True

    # A summary can carry a comparison omitted from the source row. Match both
    # the metric name and its value, never copy metrics from another item.
    metrics = [s for s in facts if METRIC.search(s) and re.search(r'\d',s)]
    if metrics:
        measures = '；'.join(metrics)
        for s in parts(group['summary']):
            values = re.findall(r'\d+(?:\.\d+)?%?', measures)
            if (values and all(x in re.findall(r'\d+(?:\.\d+)?%?',s) for x in values)
                    and all(x.lower() in s.lower() for x in METRIC.findall(measures))
                    and re.search('百分点|环比|同比', s)):
                measures = s
                break
        measures = re.sub(r'已完成全月目标的\s*(\d+(?:\.\d+)?%)，比时间进度（\d+(?:\.\d+)?%）快\s*(\d+(?:\.\d+)?)\s*个百分点',
                          r'达成率 \1，领先时间进度 \2pp', measures)
        measures = re.sub(r'(CPA|ROI) 为 ',r'\1 ',measures)
        facts = [measures]+[s for s in facts if s not in metrics and (WHEN.search(s) or re.search('超支|未完成|仅|不足|仍有|异常|暂缓|尚未|部分|涨幅|不稳定|导致|测试中',s))]
    if row['project'] and row['task']:
        # Use the short milestone from the same source section if both the
        # subject and the target date agree with this row.
        for s in parts(group['summary']):
            if name in s and WHEN.search(compact(s)) and WHEN.search(compact(s))[0] in action and not metrics:
                name = clean(row['project'])
                facts, action = [concise(s)], ''
                break
    if not facts and state:
        facts = [state]
    if not facts and not action:
        return name, '', False
    if state and re.search('超支|异常|暂缓|未完成|有误|上升|待确认|受阻',state) and state not in result+progress:
        facts.append(state)
    if action and not WHEN.search(action) and not due and not re.match('^(持续|每日|后续|预计|计划|将|已|按|根据|暂|等待)',action):
        if any(concise(p)==action for p in group['plan']):
            action='下周'+action
    if due and action and not WHEN.search(action) and WHEN.search(due):
        action = due+' '+action
    facts = distinct(facts)
    if action and facts and (action in facts or any(action in s for s in facts)):
        action=''
    if len(facts)>1 and len(name+''.join(facts)+action)>48:
        # Remove only redundant state restatements, not data, exceptions or dates.
        facts = [s for i,s in enumerate(facts) if i==0 or not re.fullmatch(r'(?:本期|本轮|本季|上述)?(?:工作|内容|数据|决算|事项|素材|项目)?(?:已完成|已发布|已处理|已确认)',s)]
    body='，'.join(distinct(facts+[action]))
    body=re.sub(r'已完成本周(.+?)，梳理了[^，]+，并与 (.+?) 对齐', r'已完成并与 \2 核对',body)
    body=body.replace('补充投放数据，完善复盘结论和优化建议','补充数据并完善优化建议')
    body=re.sub(r'已请各区域同事更新(.+?)，下周跟进各区域(.+?)更新情况$',r'已通知各区域更新\1，下周跟进',body)
    body=re.sub(r'已向设计团队提交视频制作需求，回顾范围涵盖 (.+?) 活动，预计 (.+?) 查看回顾视频初版',r'已提交 \1 回顾视频制作需求，预计 \2 查看初版',body)
    body=body.replace('回顾视频制作需求','视频制作需求') if '回顾视频' in name else body
    body=body.replace('已完成并与 ','已完成，并与 ')
    return name,body,False


def fit_line(name, body, late):
    # Prefer complete clauses over a hard character cut. Keep every KPI,
    # qualification, delay cause and deadline, even when that exceeds 50.
    limit = 48-len(name)-(2 if late else 0)
    if len(body) <= limit:
        return body
    chunks = distinct(re.split('[，。；]',body))
    if len(chunks)<2:
        return body
    keep = {0}
    for i,s in enumerate(chunks):
        if (WHEN.search(s) or METRIC.search(s) or delayed(s) or re.search(
                r'风险|未|待|暂|其余|其他区域|仅|仍|不足|异常|超支|导致|受阻|不稳|有误|预算超|^但|\d+(?:\.\d+)?%|RMB',s)
                or (late and re.search('因|回复|受|等待|出差|影响|缺少|原因',s))):
            keep.add(i)
    actions = [i for i,s in enumerate(chunks) if re.search(r'^(下周|推进|持续|完成|跟进|安排|补充|输出|调整|优化|确认|同步|收集|筛选|每日|与|按|根据|由外包)',s)]
    if actions:
        keep.add(actions[-1])
    def joined():
        return '，'.join(x for i,x in enumerate(chunks) if i in keep)
    for i in [len(chunks)-1,*range(1,len(chunks)-1)]:
        if len(joined())+len(chunks[i])+1<=limit:
            keep.add(i)
    return joined()


def render(report, latest):
    title = TITLE + '｜' + date_range(latest,report.labels.get(latest,''))
    blocks = [f'📋 **{title}**']
    for group in report.items[latest]:
        lines = []
        for row in group['rows']:
            if group['compare'] and any(r['task'] for r in group['rows']):
                row = dict(row,secondary=not row['task'])
            name, body, late = progress_line(row,group)
            if body:
                body=fit_line(name,body,late)
                lines.append((late, f"- {'🟠 ' if late else ''}{name}：{body}。"))
        if not lines:
            continue
        heading = clean(group['name'])
        if group['compare']:
            heading = ' & '.join(group['compare'].split('|')[:2])
        blocks.append(f'**{len(blocks):02}｜{heading}**\n\n' +
                      '\n'.join(distinct(line for _,line in sorted(lines,key=lambda v:v[0]))))
    if len(blocks)==1:
        raise ValueError('没有可发送的事项')
    return title, '\n\n'.join(blocks)


def summary(current, previous=None):
    report = Reports(current)
    latest = max(report.items)
    mode = report.delivery[latest]
    if previous is not None:
        before = Reports(previous)
        if not before.items or latest < max(before.items) or mode not in ('auto', 'approved'):
            return None
        if latest == max(before.items):
            if mode != 'approved' or before.delivery.get(latest) != 'hold':
                return None
    title, text = render(report,latest)
    if mode == 'approved':
        path = REPORT.with_name(f'notice-{latest}.md')
        if not path.is_file():
            raise ValueError('尚无已核对的消息文案')
        text = path.read_text(encoding='utf-8').strip()
    text += f'\n\n🔗 [查看完整周报]({BOARD}?date={latest})'
    if len(text.encode()) > 18000:
        raise ValueError('周报过长，请精简后再发送')
    return {'msgtype':'markdown','markdown':{'title':title,'text':text},'at':{'isAtAll':False}}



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
