import json
import re
import os
import msvcrt
from itertools import product

# ---------- ANSI 颜色 ----------
BRIGHT_BLUE = "\033[96m"
BRIGHT_YELLOW = "\033[93m"
BRIGHT_WHITE = "\033[97m"
RESET = "\033[0m"

# ---------- 规范化代码 ----------
def normalize_code(code):
    m = re.match(r'([A-Za-z]+)(\d+)([A-Za-z]?)', code)
    if m:
        letters = m.group(1).upper()
        num = m.group(2)
        suffix = m.group(3).lower()
        return letters + num + suffix
    return code

def is_code_token(token):
    return bool(re.match(r'^[A-Za-z]+\d+[A-Za-z]?$', token))

def load_glyph_map():
    script_dir = os.path.dirname(os.path.abspath(__file__))
    map_file = os.path.join(script_dir, "glyph_map.json")
    if os.path.exists(map_file):
        with open(map_file, 'r', encoding='utf-8') as f:
            return json.load(f)
    else:
        print("警告：未找到 glyph_map.json，混输查询可能无法正常工作。")
        return {}

glyph_map = load_glyph_map()

def load_reference(ref_path):
    script_dir = os.path.dirname(os.path.abspath(__file__))
    full_path = os.path.join(script_dir, ref_path)
    if not os.path.exists(full_path):
        print(f"警告：找不到 {ref_path}，表音单位查询功能不可用。")
        return {}
    unit_to_chars = {}
    with open(full_path, 'r', encoding='utf-8') as f:
        for line in f:
            line = line.strip()
            if not line:
                continue
            parts = line.split()
            if len(parts) >= 2:
                unit = parts[0]
                char = parts[1]
                unit_to_chars.setdefault(unit, []).append(char)
    return unit_to_chars

unit_to_chars = load_reference("reference.txt")

def load_entries(json_path):
    if not os.path.exists(json_path):
        print(f"错误：找不到 {json_path}，请先运行 parse.py 生成数据文件。")
        return []
    with open(json_path, 'r', encoding='utf-8') as f:
        return json.load(f)

# ---------- 混输匹配 ----------
def token_to_char_options(token):
    if is_code_token(token):
        code = normalize_code(token)
        ch = glyph_map.get(code)
        return [ch] if ch else []
    else:
        return unit_to_chars.get(token, [])

def parse_conditions(expr):
    conditions = []
    parts = re.split(r'[,\s]+', expr)
    for part in parts:
        part = part.strip()
        if not part:
            continue
        if '-' in part:
            tokens = [t for t in part.split('-') if t.strip()]
            if tokens:
                conditions.append({'type': 'ordered', 'tokens': tokens})
        else:
            conditions.append({'type': 'single', 'tokens': [part]})
    return conditions

def match_condition(preview, cond):
    tokens = cond['tokens']
    token_options = [token_to_char_options(t) for t in tokens]
    if any(not opts for opts in token_options):
        return False
    if cond['type'] == 'ordered':
        chars = list(preview)
        n = len(chars)
        m = len(token_options)
        if n < m:
            return False
        for i in range(n - m + 1):
            if all(chars[i+j] in token_options[j] for j in range(m)):
                return True
        return False
    else:
        return any(ch in preview for ch in token_options[0])

def query_mixed(entry, expr, strict=False):
    if not expr.strip():
        return True  # 无混输条件，视为通过
    if strict:
        tokens = []
        for part in re.split(r'[,\s]+', expr):
            part = part.strip()
            if not part:
                continue
            if '-' in part:
                tokens.extend([t for t in part.split('-') if t.strip()])
            else:
                tokens.append(part)
        token_options = [token_to_char_options(t) for t in tokens]
        if any(not opts for opts in token_options):
            return False
        preview = entry['preview']
        if len(preview) != len(token_options):
            return False
        return all(ch in opts for ch, opts in zip(preview, token_options))
    else:
        conditions = parse_conditions(expr)
        if not conditions:
            return True
        preview = entry['preview']
        return all(match_condition(preview, cond) for cond in conditions)

# ---------- 发音查询 ----------
def query_pron(entry, sub):
    if not sub:
        return True
    return sub in entry['pron']

# ---------- 含义查询（大小写不敏感） ----------
def query_meaning(entry, keywords):
    if not keywords:
        return True
    meaning_lower = entry['meaning'].lower()
    return all(kw.lower() in meaning_lower for kw in keywords)

# ---------- 解析组合查询 ----------
def parse_combined_query(cmd):
    """
    解析用户输入，返回三个条件字符串：mixed, meaning, pron
    示例："/nfr :good \nfrw" -> ('/nfr', ':good', '\nfrw')
    支持任意顺序，条件内部可含空格。
    """
    # 用正则查找所有以 '/', ':', '\' 开头的子串，直到遇到下一个这些字符或结尾
    pattern = re.compile(r'([/:\\][^/:\\]*)')
    matches = pattern.findall(cmd)
    mixed_expr = None
    meaning_expr = None
    pron_expr = None
    for m in matches:
        if m.startswith('/'):
            # 去掉前导 '/' 并存储，但保留内部空格
            mixed_expr = m[1:].strip()
        elif m.startswith(':'):
            meaning_expr = m[1:].strip()
        elif m.startswith('\\'):
            pron_expr = m[1:].strip()
    return mixed_expr, meaning_expr, pron_expr

# ---------- 分屏显示 ----------
def display_results(matches, page_size=50):
    if not matches:
        print("没有找到匹配的条目。")
        return
    total = len(matches)
    start = 0
    while start < total:
        end = min(start + page_size, total)
        for idx in range(start, end):
            item = matches[idx]
            print(f"{idx+1}. 第{item['page']}页 "
                  f"预览 {item['preview']} "
                  f"[{item['pron']}] "
                  f"{{{item['code_str']}}} "
                  f"{item['meaning']}")
        if end >= total:
            break
        print(f"\n--- 显示 {end}/{total}，按 Enter 继续，按 Backspace 取消 ---")
        key = msvcrt.getch()
        if key == b'\x08':
            print("\n查询已取消。")
            return
        elif key == b'\r':
            start = end
        else:
            start = end

# ---------- 主循环 ----------
def main():
    print(f"{BRIGHT_WHITE}D{RESET}ickson {BRIGHT_WHITE}D{RESET}ictionary of the Middle {BRIGHT_WHITE}E{RESET}gyptian: Entry {BRIGHT_WHITE}L{RESET}ookup {BRIGHT_WHITE}T{RESET}ool (DDELT)")
    script_dir = os.path.dirname(os.path.abspath(__file__))
    json_file = os.path.join(script_dir, "entries.json")
    entries = load_entries(json_file)
    if not entries:
        return
    
    print(f"加载完成，Dictionary of Middle Egyptian (Dec 1 2006) 词典共 {len(entries)} 个条目。")
    print("一、查询指令：")
    print(f"  {BRIGHT_YELLOW}\\<expr>{RESET}           发音查询（如 {BRIGHT_BLUE}\\nbty{RESET}）")
    print(f"  {BRIGHT_YELLOW}:<expr>{RESET}           英文含义查询（多个关键词用 \",\" 或空格分隔。如 {BRIGHT_BLUE}:fight{RESET}）")
    print(f"  {BRIGHT_YELLOW}/<expr>{RESET}           混输查询（无序/有序/严格）")
    print("  混输查询：支持 Gardiner Code 和表音单位的混合查询。")
    print("       例如：除了输入 Gardiner Code 之外，输入的\"r\"将被映射为\"𓂋\"，\"g\"将被映射为\"𓎼\"等。")
    print("    混输查询模式——宽松和严格：")
    print("       宽松模式：无序/有序/混合匹配，若都包含则视为匹配。")
    print(f"         无序：空格或逗号分隔，如 {BRIGHT_BLUE}/nw G43{RESET}，则含W24和G43的条目都将匹配。")
    print(f"         有序：用连字符\"-\"分隔，表示前后紧挨为一个整体，如 {BRIGHT_BLUE}/anx-n-x{RESET}，则只匹配含有\"S34 N35 Aa1\"整体的条目。")
    print(f"         混合：如{BRIGHT_BLUE}/N35 nfr-f-r{RESET}，则匹配含有\"F35 I9 D21\"整体且含有\"N35\"的条目。")
    print(f"       严格模式：以 {BRIGHT_BLUE}/!{RESET} 开头，其他语法不变。")
    print(f"         严格模式下，匹配的字符与所输入的完全一致，且所有 \",\" \"-\" 均视为空格。如 {BRIGHT_BLUE}/!wsr{RESET} 匹配只含有\"𓄊\"的条目。")
    print(f"  {BRIGHT_YELLOW}[\\<expr1>][/<expr2>][:<expr3>]{RESET}           组合查询")
    print(f"  组合查询：可同时使用多个（2-3个）条件，不同类型的条件用空格分隔。")
    print(f"       例如： {BRIGHT_BLUE}/nfr :good \\nfrw{RESET}（不计顺序，如{BRIGHT_BLUE}:good /nfr \\nfrw{RESET}也可）")
    print("二、语法标记：")
    print(".1        单数标记")
    print(".2        双数标记")
    print(".3/.pl    三数、复数标记")
    print("三、意符：")
    print("     常用 .man/.eat/.female/.move/.flesh/.strong/.effort/.sky/.sun/.fire/.abstract/.god/.ra")
    print(f"     文件 {BRIGHT_WHITE}reference.txt{RESET} 中存储大量以\".\"开头的意符，且用户可自行添加。")
    print(f"特殊标记可以与混输查询结合使用，如 {BRIGHT_BLUE}/nfr .1{RESET}，表示匹配含有单数标记的nfr（若为无序匹配，中间必须有空格或逗号）。")
    print("--------------------------------------------------")
    print(f"示例：1.{BRIGHT_BLUE}/!nfr .1{RESET}    2.{BRIGHT_BLUE}/S12-N33-.3{RESET}    3.{BRIGHT_BLUE}/!i mn n .god{RESET}    4.{BRIGHT_BLUE}:except \\xw{RESET}    5.{BRIGHT_BLUE}/ir-r i t{RESET}")
    print("输入 'exit' 或 'quit' 退出。")
    print("--------------------------------------------------")
    print("By @QuartzQuincy2019 (github.com)")
    print("--------------------------------------------------")

    while True:
        print(f"{BRIGHT_BLUE}> ", end='', flush=True)
        cmd = input()
        print(RESET, end='', flush=True)
        cmd = cmd.strip()

        if cmd.lower() in ('exit', 'quit'):
            break
        if not cmd:
            continue

        # 解析组合查询
        mixed_expr, meaning_expr, pron_expr = parse_combined_query(cmd)

        # 如果没有识别任何条件，提示错误
        if mixed_expr is None and meaning_expr is None and pron_expr is None:
            print("未识别有效查询条件，请以 '/', ':', '\\' 开头。")
            continue

        # 检测严格模式
        strict = False
        if mixed_expr and mixed_expr.startswith('!'):
            strict = True
            mixed_expr = mixed_expr[1:].strip()

        # 筛选条目
        matched = []
        for entry in entries:
            ok = True
            if mixed_expr is not None:
                if not query_mixed(entry, mixed_expr, strict):
                    ok = False
            if ok and meaning_expr is not None:
                # 分割含义关键词
                keywords = re.split(r'[,\s]+', meaning_expr)
                keywords = [k for k in keywords if k]
                if not query_meaning(entry, keywords):
                    ok = False
            if ok and pron_expr is not None:
                if not query_pron(entry, pron_expr):
                    ok = False
            if ok:
                matched.append(entry)

        if matched:
            print(f"找到 {len(matched)} 个匹配条目：")
            display_results(matched)
        else:
            print("未找到匹配条目。")

if __name__ == "__main__":
    main()