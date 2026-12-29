"""Reject unrelated boilerplate sometimes returned by short MT queries."""
import re
# Only reject a generated web label when the original lacks matching evidence.
# Keep literal UI strings (FAQ, Korean, Related posts, etc.) usable.
WEB_LABELS=tuple((re.compile(ko),re.compile(src,re.I)) for ko,src in (
    (r'자주\s*묻는\s*질문',r'faq|frequently|questions|常见问题|常見問題|よくある質問'),
    (r'관련\s*(?:기사|링크|게시물)',r'related|links?|articles?|posts?|相关|相關|関連|链接|連結|リンク'),
    (r'기타\s*제품',r'products?|goods|items?|商品|产品|產品|製品'),
    (r'이름\s*[*]',r'name|姓名|名字|名称|名稱|名前'),
    (r'오시는\s*길',r'direction|location|find us|address|route|map|路线|路線|地址|地図|アクセス'),
    (r'(?:인기\s*)?카테고리',r'categor|类别|類別|分类|分類|カテゴリ'),
    (r'팟캐스트',r'podcast|播客|ポッドキャスト'),
    (r'견적\s*요청',r'quot|estimate|报价|報價|見積'),
    (r'공지\s*사항',r'announc|notice|news|公告|通知|お知らせ'),
    (r'맨\s*위로',r'top|upward|顶部|頂部|トップ|一番上'),
    (r'뚱\s*베어',r'bear|熊|クマ|くま'),
    (r'(?:^|[.!?]\s*|\s|%s)한국어(?=$|[^가-힣])',r'korea|한국|韩|韓|朝鲜|朝鮮'),
    (r'(?:^|[.!?]\s*|%s|인기\s*있는\s+)(?:자세히|더)\s*보기(?!\s*좋)',r'more|view|details|show|更多|详细|詳細|查看|表示|見る|もっと'),
))
def web_label(src,tgt):
    if not tgt:return False
    return any(out.search(tgt) and not original.search(src) for out,original in WEB_LABELS)

def boilerplate(src,tgt):
    if not tgt:return False
    if web_label(src,tgt):return True
    if re.search(r'토토\s*사이트|바카라\s*사이트|카지노\s*사이트',tgt) and not re.search('toto|casino|baccarat|카지노|百家乐|カジノ',src,re.I):return True
    if re.search(r'관련\s*상품|회사\s*소개|제품\s*정보|사이트\s*맵|고객\s*센터|연락처|회원\s*가입',tgt):
        return not re.search(r'related (?:items|goods)|company|about us|product|site ?map|contact|service|sign ?up|register|公司|产品|產品|客服|联系|聯繫|登録|会社|商品|製品|連絡',src,re.I)
    return False

def short_alert(src):
    # Restrict this fallback to a complete machine-status construction.
    m=re.fullmatch(r'(?:an? |the )?([a-z]+) (detected|lost|depleted|restored|destroyed|offline|online|activated|deactivated|ready)[.!]?',src.strip(),re.I)
    if not m:return
    noun={'fire':'화재','smoke':'연기','danger':'위험','enemy':'적','target':'대상','power':'전력','signal':'신호','fuel':'연료','energy':'에너지','battery':'배터리','system':'시스템','shield':'보호막','light':'빛','water':'물','motion':'움직임','threat':'위협','trap':'함정','oxygen':'산소'}.get(m[1].lower())
    action={'detected':'감지','lost':'소실','depleted':'고갈','restored':'복구','destroyed':'파괴됨','offline':'작동 중지','online':'가동 중','activated':'활성화','deactivated':'비활성화','ready':'준비 완료'}[m[2].lower()]
    if noun:return noun+' '+action+(src[-1] if src.endswith(('!','.')) else '')

def recover(route,lang,src,text):
    if not boilerplate(src,text):return text
    if lang=='en':
        alert=short_alert(src)
        if alert:return alert
    if not route or len(src)>120 or re.search(r'[{}<>%]',src):return None
    from display_pipeline import display_valid
    from meaning_guard import warning
    variants=[]
    if lang=='en' and src.isupper():variants.append(src.capitalize())
    if not src.endswith(('.','!','?','。','！','？')):variants.append((src.capitalize() if src.isupper() else src)+('.' if lang=='en' else '。'))
    for v in variants:
        candidate=route.translate(v).strip()
        if lang=='en' and re.search(r'\bspawnpoint\b',src,re.I):
            candidate=re.sub(r'\bspawnpoint\b','생성 지점',candidate,flags=re.I)
            if re.search(r'\borganic\s+spawnpoint\b',src,re.I):
                candidate=candidate.replace('유기 생성 지점','유기체 생성 지점')
        if re.search('[A-Za-z]{3,}',candidate):continue
        if not boilerplate(src,candidate) and display_valid(src,candidate) and not warning(src,candidate):
            return candidate
    return None
