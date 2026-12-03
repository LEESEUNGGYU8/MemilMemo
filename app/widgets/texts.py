"""위젯 화면 문구(한국어, 영어, 일본어, 간체, 번체, 스페인어).

위젯 묶음은 앱의 언어 사전(app/locales)에 키를 더하지 않고 여기에 따로 둔다.
언어는 앱이 정한 것(:func:`app.i18n.current_language`)을 따르고, 그 언어의 글이 없으면
영어로, 키가 없으면 키 그대로 보인다."""
from __future__ import annotations

LANGS = ("ko", "en", "ja", "zh-Hans", "zh-Hant", "es")

# 줄마다 (한국어, 영어, 일본어, 간체, 번체, 스페인어).
_T: dict[str, tuple[str, ...]] = {
    # 종류 이름(넣기 메뉴에 쓴다)
    "kind.vote": ("투표", "Poll", "投票", "投票", "投票", "Encuesta"),
    "kind.order": ("주문 모으기", "Order list", "注文まとめ", "点单汇总", "點餐統計",
                   "Lista de pedidos"),
    "kind.ladder": ("사다리 타기", "Ladder game", "あみだくじ", "鬼脚图", "畫鬼腳",
                    "Escalera de la suerte"),
    "kind.dday": ("D-day", "D-day", "D-day", "倒数日", "倒數日", "Cuenta regresiva"),
    "kind.calendar": ("달력", "Calendar", "カレンダー", "日历", "日曆", "Calendario"),
    "kind.graph": ("그래프", "Chart", "グラフ", "图表", "圖表", "Gráfico"),
    "kind.omok": ("오목", "Gomoku", "五目並べ", "五子棋", "五子棋", "Gomoku"),
    # 바탕
    "bg.title": ("바탕", "Background", "背景", "背景", "背景", "Fondo"),
    "bg.white": ("흰색", "White", "白", "白色", "白色", "Blanco"),
    "bg.clear": ("투명", "Clear", "透明", "透明", "透明", "Transparente"),
    # 여럿이 쓰는 단추
    "common.close": ("마감", "End", "締め切る", "截止", "截止", "Cerrar"),
    "common.reopen": ("다시 열기", "Reopen", "再開する", "重新开放", "重新開放", "Reabrir"),
    "common.closed": ("마감", "Ended", "締め切り", "已截止", "已截止", "Cerrado"),
    "common.apply": ("적용", "Apply", "適用", "应用", "套用", "Aplicar"),
    # 위젯 메뉴
    "menu.more": ("위젯 메뉴", "Widget menu", "ウィジェットメニュー", "小组件菜单", "小工具選單",
                  "Menú del widget"),
    # 투표
    "vote.people": ("{n}명 참여", "{n} voted", "{n}人が投票", "{n}人已投票", "{n}人已投票",
                    "Participantes: {n}"),
    "vote.empty": ("항목이 없습니다", "No options", "項目がありません", "没有选项", "沒有選項",
                   "Sin opciones"),
    "vote.add": ("항목 추가", "Add option", "項目を追加", "添加选项", "新增選項",
                 "Agregar opción"),
    # 주문 모으기
    "order.total": ("모두 {n}", "Total {n}", "合計 {n}", "共 {n}", "共 {n}", "Total {n}"),
    "order.add": ("메뉴 추가", "Add item", "メニューを追加", "添加菜品", "新增品項",
                  "Agregar artículo"),
    "order.clear_mine": ("내 주문 삭제", "Clear mine", "自分の注文を消す", "清除我的点单",
                         "清除我的點餐", "Borrar mi pedido"),
    "order.empty": ("메뉴가 없습니다", "No items", "メニューがありません", "没有菜品", "沒有品項",
                    "Sin artículos"),
    # 사다리 타기
    "ladder.start": ("시작", "Start", "スタート", "开始", "開始", "Empezar"),
    "ladder.reset": ("다시", "Reset", "やり直す", "重来", "重來", "Reiniciar"),
    "ladder.people": ("참가자", "Players", "参加者", "参与者", "參加者", "Participantes"),
    "ladder.results": ("결과", "Results", "結果", "结果", "結果", "Resultados"),
    "ladder.people_n": ("{n}명", "{n} players", "{n}人", "{n}人", "{n}人",
                        "{n} participantes"),
    # D-day
    "dday.no_date": ("날짜 없음", "No date", "日付なし", "无日期", "無日期", "Sin fecha"),
    "dday.label": ("이름", "Label", "名前", "名称", "名稱", "Nombre"),
    # 달력
    "cal.month": ("{y}년 {m}월", "{mon} {y}", "{y}年{m}月", "{y}年{m}月", "{y}年{m}月",
                  "{mon} de {y}"),
    "cal.month_short": ("{y}.{m}", "{mon} {y}", "{y}/{m}", "{y}/{m}", "{y}/{m}", "{mon} {y}"),
    "cal.weekdays": ("일,월,화,수,목,금,토", "Sun,Mon,Tue,Wed,Thu,Fri,Sat",
                     "日,月,火,水,木,金,土", "日,一,二,三,四,五,六", "日,一,二,三,四,五,六",
                     "Dom,Lun,Mar,Mié,Jue,Vie,Sáb"),
    "cal.months": ("1월,2월,3월,4월,5월,6월,7월,8월,9월,10월,11월,12월",
                   "January,February,March,April,May,June,July,August,September,"
                   "October,November,December",
                   "1月,2月,3月,4月,5月,6月,7月,8月,9月,10月,11月,12月",
                   "1月,2月,3月,4月,5月,6月,7月,8月,9月,10月,11月,12月",
                   "1月,2月,3月,4月,5月,6月,7月,8月,9月,10月,11月,12月",
                   "enero,febrero,marzo,abril,mayo,junio,julio,agosto,septiembre,"
                   "octubre,noviembre,diciembre"),
    "cal.day": ("{d}일", "{d}", "{d}日", "{d}日", "{d}日", "{d}"),
    "cal.more": ("외 {n}개", "{n} more", "ほか{n}件", "另外{n}项", "另外{n}項", "{n} más"),
    "cal.none": ("일정 없음", "No events", "予定なし", "无日程", "無行程", "Sin eventos"),
    "cal.today": ("오늘", "Today", "今日", "今天", "今天", "Hoy"),
    "cal.pack.holidays": ("공휴일", "Holidays", "祝日", "节假日", "國定假日", "Festivos"),
    "cal.pack.observances": ("기념일", "Observances", "記念日", "纪念日", "紀念日",
                             "Fechas especiales"),
    "cal.pack.tax": ("세무 신고일", "Tax dates", "税務申告日", "报税日", "報稅日",
                     "Fechas fiscales"),
    "cal.day_off": ("쉬는 날", "Day off", "休み", "休息日", "休假日", "Día libre"),
    "cal.add_day_off": ("쉬는 날로 설정", "Mark as day off", "休みにする", "设为休息日",
                        "設為休假日", "Marcar como día libre"),
    "cal.remove_day_off": ("쉬는 날 해제", "Remove day off", "休みを外す", "取消休息日",
                           "取消休假日", "Quitar día libre"),
    # 홍콩과 대만이 있어 '나라' 대신 '지역'.
    "cal.country": ("지역", "Region", "地域", "地区", "地區", "Región"),
    "cal.prev": ("이전 달", "Previous month", "前の月", "上个月", "上個月", "Mes anterior"),
    "cal.next": ("다음 달", "Next month", "次の月", "下个月", "下個月", "Mes siguiente"),
    "cal.no_table": ("이 해의 공휴일 표가 없습니다", "No holiday table for this year",
                     "この年の祝日表がありません", "没有该年的节假日数据", "沒有該年的假日資料",
                     "No hay festivos para este año"),
    "country.KR": ("한국", "South Korea", "韓国", "韩国", "韓國", "Corea del Sur"),
    "country.JP": ("일본", "Japan", "日本", "日本", "日本", "Japón"),
    "country.US": ("미국", "United States", "アメリカ", "美国", "美國", "Estados Unidos"),
    "country.CN": ("중국", "Mainland China", "中国", "中国大陆", "中國大陸", "China"),
    "country.TW": ("대만", "Taiwan", "台湾", "中国台湾", "臺灣", "Taiwán"),
    "country.HK": ("홍콩", "Hong Kong", "香港", "中国香港", "香港", "Hong Kong"),
    "country.ES": ("스페인", "Spain", "スペイン", "西班牙", "西班牙", "España"),
    "country.MX": ("멕시코", "Mexico", "メキシコ", "墨西哥", "墨西哥", "México"),
    # 날짜
    "date.full": ("{y}년 {m}월 {d}일 ({wd})", "{wd}, {mon} {d}, {y}", "{y}年{m}月{d}日({wd})",
                  "{y}年{m}月{d}日 周{wd}", "{y}年{m}月{d}日({wd})",
                  "{wd}, {d} de {mon} de {y}"),
    "date.short": ("{m}월 {d}일 ({wd})", "{wd}, {mon} {d}", "{m}月{d}日({wd})",
                   "{m}月{d}日 周{wd}", "{m}月{d}日({wd})", "{wd}, {d} de {mon}"),
    # 그래프
    "graph.bar": ("막대", "Bar", "棒", "柱形", "長條", "Barras"),
    "graph.line": ("꺾은선", "Line", "折れ線", "折线", "折線", "Líneas"),
    "graph.edit": ("데이터 수정", "Edit data", "データを編集", "编辑数据", "編輯資料",
                   "Editar datos"),
    "graph.empty": ("데이터 없음", "No data", "データなし", "无数据", "無資料", "Sin datos"),
    "graph.shape": ("모양", "Type", "種類", "类型", "類型", "Tipo"),
    "graph.add": ("데이터 추가", "Add data", "データを入れる", "添加数据", "新增資料",
                  "Agregar datos"),
    # 오목
    "omok.black": ("흑", "Black", "黒", "黑", "黑", "Negras"),
    "omok.white": ("백", "White", "白", "白", "白", "Blancas"),
    "omok.turn": ("{name} 차례", "{name} to move", "{name}の番", "轮到{name}", "輪到{name}",
                  "Turno de {name}"),
    "omok.won": ("{name} 승리", "{name} wins", "{name}の勝ち", "{name}获胜", "{name}獲勝",
                 "Gana {name}"),
    "omok.draw": ("무승부", "Draw", "引き分け", "平局", "平手", "Empate"),
    "omok.new": ("새 판", "New game", "新しい対局", "新对局", "新對局", "Nueva partida"),
    # 공유 PC 가 거절한 까닭
    "err.bad_op": ("알 수 없는 동작입니다", "Unknown action", "不明な操作です", "未知操作",
                   "未知的操作", "Acción desconocida"),
    "err.invalid": ("잘못된 값입니다", "Invalid value", "無効な値です", "无效的值", "無效的值",
                    "Valor no válido"),
    "err.not_allowed": ("만든 사람만 할 수 있습니다", "Only the creator can do this",
                        "作成者だけが操作できます", "只有创建者可以操作", "只有建立者可以操作",
                        "Solo quien lo creó puede hacerlo"),
    "err.closed": ("마감했습니다", "Closed", "締め切りました", "已截止", "已截止", "Está cerrado"),
    "err.too_large": ("위젯이 너무 큽니다", "The widget is too large",
                      "ウィジェットが大きすぎます", "小组件太大", "小工具太大",
                      "El widget es demasiado grande"),
    "err.limit": ("더 추가할 수 없습니다", "No more can be added", "これ以上追加できません",
                  "无法再添加", "無法再新增", "No se puede agregar más"),
    "err.not_found": ("없는 항목입니다", "Item not found", "項目がありません", "找不到该项",
                      "找不到該項目", "No se encontró el elemento"),
    "err.exists": ("이미 있습니다", "Already exists", "すでにあります", "已存在", "已存在",
                   "Ya existe"),
    "err.started": ("이미 시작했습니다", "Already started", "すでに始まっています", "已经开始",
                    "已經開始", "Ya empezó"),
    "err.not_started": ("아직 시작하지 않았습니다", "Not started yet", "まだ始まっていません",
                        "尚未开始", "尚未開始", "Aún no empieza"),
    "err.game_over": ("끝난 판입니다", "The game is over", "対局は終わりました", "对局已结束",
                      "對局已結束", "La partida terminó"),
    "err.not_your_turn": ("차례가 아닙니다", "Not your turn", "あなたの番ではありません",
                          "还没轮到你", "還沒輪到你", "No es tu turno"),
    "err.occupied": ("이미 둔 자리입니다", "Already taken", "すでに石があります", "此处已有棋子",
                     "此處已有棋子", "Esa casilla está ocupada"),
    "err.newer": ("앱을 업데이트하세요", "Update the app", "アプリを更新してください", "请更新应用",
                  "請更新應用程式", "Actualiza la app"),
}


def lang() -> str:
    """지금 앱의 언어. 앱 밖(순수 시험 등)에서는 한국어."""
    try:
        from .. import i18n
        code = i18n.current_language()
    except Exception:  # noqa: BLE001  Qt 없이 부를 때
        code = "ko"
    return code if code in LANGS else "ko"


def tr(key: str, /, *, language: str | None = None, **kwargs) -> str:
    row = _T.get(key)
    if row is None:
        return key
    code = language if language in LANGS else lang()
    i = LANGS.index(code)
    text = (row[i] if i < len(row) else "") or row[1] or row[0]
    if kwargs:
        try:
            return text.format(**kwargs)
        except (KeyError, IndexError, ValueError):
            return text
    return text


def tr_list(key: str, *, language: str | None = None) -> list[str]:
    return tr(key, language=language).split(",")


def all_texts() -> dict[str, tuple[str, ...]]:
    """모든 문구(검토와 시험용)."""
    return dict(_T)


def format_date(d, *, language: str | None = None, short: bool = False) -> str:
    """'2026년 12월 5일 (토)' 꼴. ``short`` 면 해를 뺀다('12월 5일 (토)')."""
    code = language if language in LANGS else lang()
    wd = tr_list("cal.weekdays", language=code)[(d.weekday() + 1) % 7]
    mon = tr_list("cal.months", language=code)[d.month - 1]
    return tr("date.short" if short else "date.full", language=code, y=d.year, m=d.month,
              d=d.day, wd=wd, mon=mon)


def format_number(value) -> str:
    """정수는 천 단위 쉼표, 소수는 둘째 자리까지(뒤의 0 은 뺀다)."""
    if isinstance(value, bool) or value is None:
        return ""
    if isinstance(value, int) or float(value).is_integer():
        return f"{int(value):,}"
    text = f"{value:,.2f}".rstrip("0").rstrip(".")
    return text
