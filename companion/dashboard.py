"""Read-only, loopback-only progress view. No browser, focus or input hooks."""
import json,time,urllib.request,sys
def render(s):
    learning=s.get('learning') or {};ocr=s.get('image_ocr') or {};w=s.get('worker_ms') or {}
    g=learning.get('quality_guard') or {}
    layout=s.get('layout') or {} if s.get('game_connected') else {}
    def score(key):
        n=learning.get(key)
        return '-' if n is None else str(round(n,2))
    return '\n'.join([
        time.strftime('%H:%M:%S')+'  자동 한글화 '+s.get('version','')+'  '+('게임 연결됨' if s.get('game_connected') else '게임 연결 대기'),
        {'starting':'검수 번역 사용 가능', 'model':'검수 번역 사용 가능 · 번역 모델 준비 중','catalog':'게임 용어 연결 중','phrases':'검수 표현 학습 중','languages':'언어 자료 연결 중','ready':'초벌 및 정밀 번역 준비 완료'}.get(s.get('phase'),'')+(' · 저장한 표현 재사용' if s.get('index_reused') else ''),
        f"게임 표현 {s.get('catalog_entries',0)}  학습 표현 {s.get('learned_phrases',0)}  수치 문구 {(s.get('displayed') or {}).get('numeric',0)}  요청 {s.get('requested_items',0)}  초벌 대기 {s.get('queued',0)}  정밀 대기 {s.get('refining',0)}  비교 {s.get('refined',0)}  교체 {s.get('replaced',0)}",
        f"대사 학습  일본어 적용 {s.get('lexical_counts',{}).get('ja',0)}  중국어 평가용 {s.get('lexical_counts',{}).get('zh',0)}",
        f"말투 조정 {s.get('displayed',{}).get('styled',0)}회  작업 시간 중앙값 {w.get('median_ms') or '-'}ms  하위 95% 경계 {w.get('p95_ms') or '-'}ms  오류 {s.get('errors',0)}",
        f"화면 문구  맞춤 {layout.get('fit','-')}  공간 부족 의심 {layout.get('overflow','-')}",
        f"이미지 {ocr.get('recognized_assets',0)}  인식 문구 {ocr.get('recognized_lines',0)}  배경 재시도 {ocr.get('contrast_retries',0)}",
        f"학습 {learning.get('status','대기')}  {learning.get('current_step',0)}/{learning.get('planned_steps','-')}  초벌 후보 {learning.get('self_training_examples',0)}",
        f"학습 전 의미 검사  {learning.get('semantic_filter',learning.get('phase','-'))}  검수 추천 {learning.get('semantic_flags',0)}개  불일치 제외 {(learning.get('pseudo_exclusions') or {}).get('semantic_mismatch',0)}개  검증 대기 {(learning.get('pseudo_exclusions') or {}).get('awaiting_semantic_check',0)}개",
        f"무관한 안내 문구 제외  {(learning.get('pseudo_exclusions') or {}).get('unrelated_web_label',0)}건",
        f"이번 학습 예문 {learning.get('distinct_rows_this_job',0)}종  누적 추출 {learning.get('sample_position',0)}회  조정값 복원 {'예' if learning.get('optimizer_resumed') else '아니요'}",
        f"검수 예문 누적 {(learning.get('reviewed_stream') or learning).get('sample_position',0)}회  초벌 묶음 변경 {'예' if learning.get('teacher_pool_changed') else '아니요'}  현재 묶음에서 초벌 추출 {(learning.get('teacher_stream') or {}).get('sample_position',0)}회",
        f"문자 유사도  기본 {score('baseline_chrf')}  후보 {score('candidate_hybrid_chrf')}  개선 {g.get('improvements','-')}  후퇴 {g.get('regressions','-')}",
        '자동 복구 이력  '+str((s.get('deployment') or {}).get('recovery_reason','없음'))])
def main():
    while True:
        try:
            with urllib.request.build_opener(urllib.request.ProxyHandler({})).open('http://127.0.0.1:18746/v1/status',timeout=2) as r:
                print(render(json.load(r)),flush=True)
        except (OSError,ValueError):print('번역 서버 연결 대기 중',flush=True)
        if '--once' in sys.argv:return
        time.sleep(10)
if __name__=='__main__':main()
