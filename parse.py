import pdfplumber
import re
import os
import time
import unicodedata
import json

# ---------- 规范化代码 ----------
def normalize_code(code):
    m = re.match(r'([A-Za-z]+)(\d+)([A-Za-z]?)', code)
    if m:
        letters = m.group(1).upper()
        num = m.group(2)
        suffix = m.group(3).lower()
        return letters + num + suffix
    return code

# ---------- 构建映射（修正版） ----------
def build_glyph_map_from_unicode():
    glyph_map = {}
    debug_names = {}
    for cp in range(0x13000, 0x1342F + 1):
        try:
            ch = chr(cp)
            name = unicodedata.name(ch)
        except ValueError:
            continue
        if name.startswith("EGYPTIAN HIEROGLYPH "):
            code_str = name[len("EGYPTIAN HIEROGLYPH "):]  # 如 "A006" 或 "A006A"
            debug_names[hex(cp)] = name
            # 匹配大写字母、数字、可能的字母后缀（大小写均可）
            m = re.match(r'([A-Z]+)(\d+)([A-Za-z]?)', code_str)
            if m:
                letters = m.group(1).upper()
                num = m.group(2)
                suffix = m.group(3).lower()  # 转为小写，统一键名
                num = str(int(num))  # 去掉前导零
                code = letters + num + suffix
                glyph_map[code] = ch
    # 保存调试信息
    script_dir = os.path.dirname(os.path.abspath(__file__))
    debug_file = os.path.join(script_dir, "debug_names.json")
    with open(debug_file, 'w', encoding='utf-8') as f:
        json.dump(debug_names, f, ensure_ascii=False, indent=2)
    print(f"已保存所有码点名称到 {debug_file}")
    return glyph_map

def load_or_build_glyph_map():
    script_dir = os.path.dirname(os.path.abspath(__file__))
    map_file = os.path.join(script_dir, "glyph_map.json")
    
    if os.path.exists(map_file):
        print(f"加载已有映射文件: {map_file}")
        with open(map_file, 'r', encoding='utf-8') as f:
            glyph_map = json.load(f)
        return glyph_map
    else:
        print("构建映射表...")
        glyph_map = build_glyph_map_from_unicode()
        # 保存为 JSON
        with open(map_file, 'w', encoding='utf-8') as f:
            json.dump(glyph_map, f, ensure_ascii=False, indent=2)
        print(f"映射表已保存到 {map_file}")
        print("\n请检查以下文件：")
        print("  - debug_names.json : 包含所有码点的原始名称")
        print("  - glyph_map.json   : 生成的键-字符映射")
        print("如有错误，请手动修正 glyph_map.json，然后按任意键继续...")
        input("修正后按回车继续解析 PDF。")
        # 重新加载修正后的映射
        with open(map_file, 'r', encoding='utf-8') as f:
            glyph_map = json.load(f)
        return glyph_map

glyph_map = load_or_build_glyph_map()

# ---------- 以下为 PDF 解析部分（不变） ----------
def is_noise_line(text):
    text = text.strip()
    if not text:
        return True
    if "Dictionary of Middle Egyptian" in text:
        return True
    if re.match(r'^[A-Z]\s*-\s*[A-Za-z]+', text):
        return True
    if re.match(r'^\s*\d+\s*$', text):
        return True
    return False

def get_noise_tops(words):
    if not words:
        return set()
    words_sorted = sorted(words, key=lambda w: w['top'])
    lines = []
    current_line = []
    last_top = None
    for w in words_sorted:
        top = w['top']
        if last_top is None or abs(top - last_top) > 5:
            if current_line:
                lines.append(current_line)
            current_line = [w]
            last_top = top
        else:
            current_line.append(w)
    if current_line:
        lines.append(current_line)

    noise_tops = set()
    for line_words in lines:
        line_text = " ".join(w['text'] for w in line_words)
        if is_noise_line(line_text):
            for w in line_words:
                noise_tops.add(w['top'])
    return noise_tops

def parse_pdf(pdf_path):
    pattern = re.compile(r'\[([^\]]*)\]\s*([^{]*?)\s*\{([^}]*)\}')
    results = []
    pending = ""

    start_time = time.time()
    last_log_time = start_time
    processed_pages = 0

    with pdfplumber.open(pdf_path) as pdf:
        total_pages = len(pdf.pages)
        start_page = 4

        for page_num in range(start_page, total_pages):
            page = pdf.pages[page_num]
            page_width = page.width
            mid_x = page_width / 2

            words = page.extract_words(x_tolerance=3, y_tolerance=3)
            if not words:
                continue

            noise_tops = get_noise_tops(words)
            left_words = [w for w in words if w['x0'] < mid_x and w['top'] not in noise_tops]
            right_words = [w for w in words if w['x0'] >= mid_x and w['top'] not in noise_tops]

            def process_column(word_list, current_pending):
                if not word_list and not current_pending:
                    return current_pending

                word_list.sort(key=lambda w: (w['top'], w['x0']))
                lines = []
                current_line_words = []
                last_top = None
                for w in word_list:
                    top = w['top']
                    if last_top is None or abs(top - last_top) > 5:
                        if current_line_words:
                            lines.append(" ".join(w2['text'] for w2 in current_line_words))
                            current_line_words = []
                        current_line_words.append(w)
                        last_top = top
                    else:
                        current_line_words.append(w)
                if current_line_words:
                    lines.append(" ".join(w2['text'] for w2 in current_line_words))

                column_text = " ".join(lines)
                full_text = current_pending + " " + column_text if current_pending else column_text

                matches = list(pattern.finditer(full_text))
                valid_matches = [m for m in matches if '[' not in m.group(3)]

                if not valid_matches:
                    return full_text

                last_match = valid_matches[-1]
                new_pending = full_text[last_match.end():]

                for m in valid_matches:
                    code_str = m.group(3).strip()
                    raw_codes = code_str.split() if code_str else []
                    code_list = [normalize_code(c) for c in raw_codes]
                    preview = ''.join(glyph_map.get(c, '') for c in code_list)
                    results.append({
                        "page": page_num + 1,
                        "pron": m.group(1).strip(),
                        "meaning": m.group(2).strip(),
                        "code_list": code_list,
                        "code_str": code_str,
                        "preview": preview
                    })
                return new_pending

            pending = process_column(left_words, pending)
            pending = process_column(right_words, pending)

            processed_pages += 1
            current_time = time.time()
            if current_time - last_log_time >= 5:
                elapsed = current_time - start_time
                avg_time_per_page = elapsed / processed_pages
                remaining_pages = (total_pages - start_page) - processed_pages
                estimated_seconds = avg_time_per_page * remaining_pages
                print(f"已处理第 {page_num+1} / {total_pages} 页，"
                      f"当前条目数: {len(results)}，"
                      f"预计剩余时间: {int(estimated_seconds)} 秒", flush=True)
                last_log_time = current_time

    print(f"最终解析到 {len(results)} 个条目", flush=True)
    return results

def main():
    script_dir = os.path.dirname(os.path.abspath(__file__))
    pdf_file = os.path.join(script_dir, "DicksonDictionary.pdf")
    if not os.path.exists(pdf_file):
        print(f"错误：找不到 {pdf_file}")
        return

    print("开始解析 PDF...")
    entries = parse_pdf(pdf_file)

    out_file = os.path.join(script_dir, "entries.json")
    with open(out_file, "w", encoding="utf-8") as f:
        json.dump(entries, f, ensure_ascii=False, indent=2)
    print(f"已保存 {len(entries)} 个条目到 {out_file}")

if __name__ == "__main__":
    main()