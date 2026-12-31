"""스크린샷에 쓰는 예시 내용(언어별).

소개 페이지와 스토어 그림에 나오는 메모, 폴더, 사람 이름, 그림 속 글자다.
``capture_screenshots.py`` 가 ``--lang`` 에 맞는 것을 골라 데모 데이터를 만든다.
여섯 언어의 모양(항목 수, 순서)은 같아야 한다."""
from __future__ import annotations

DEMO = {
    "ko": {
        # 나, 함께 쓰는 두 사람, 예전에 접속했던 사람
        "people": ("지우", "하준", "서연", "민호"),
        "folders": ("업무", "매장 리뉴얼", "개인"),
        "meeting": {
            "title": "주간 회의 메모",
            "items": ("신규 거래처 견적은 금요일까지 회신",
                      "창고 재고 실사 일정 확정",
                      "택배 마감 시간 오후 4시로 변경"),
            "next": "다음 회의 25일 오전 10시",
            # (지금 글, 고치기 전 글): 수정 이력에 나온다
            "edit": ("오후 4시로 변경", "오후 3시"),
        },
        "todo": {
            "title": "이번 주 할 일",
            "items": ("세금계산서 발행", "택배 송장 출력", "거래명세서 정리",
                      "프린터 토너 주문", "금요일 회식 장소 예약"),
            "edit": ("금요일 회식 장소 예약", "회식 장소 알아보기"),
        },
        "plan": {
            "title": "매장 배치 시안",
            "text1": "입구 쪽 행사 매대를 한 칸 넓히는 안입니다.",
            "text2": "주말 방문객이 평일의 두 배라 계산대 앞 동선을 비웁니다.",
            "entrance": "입구",
            "blocks": ("계산대", "진열 A", "진열 B", "신상품", "행사 매대", "창고"),
            "chart": "요일별 방문객",
            "days": ("월", "화", "수", "목", "금", "토", "일"),
        },
        "info": {
            "title": "사무실 정보",
            # (경로, 보이는 글, 폴더인가)
            "links": (("\\\\NAS\\업무", "업무 공유 폴더", True),
                      ("\\\\NAS\\업무\\연락망.xlsx", "비상 연락망", False),
                      ("\\\\NAS\\업무\\규정\\취업규칙.pdf", "취업규칙", False),
                      ("\\\\NAS\\업무\\양식\\휴가신청서.hwp", "휴가 신청서 양식", False)),
            "web": "복합기 관리 화면",
            # (앞, 형광펜을 칠한 부분, 뒤)
            "room": ("회의실 예약은 ", "이 메모에 이름과 시간", "을 적어 주세요."),
        },
        "me": {
            "title": "개인 메모",
            "items": ("치과 예약 목요일 6시 반", "어머니 생신 선물 고르기",
                      "자동차 보험 갱신"),
        },
        "lunch": {
            "title": "점심 주문 받아요",
            "items": ("김치찌개 2 (지우, 서연)", "제육볶음 1 (하준)"),
            "note": "11시 40분에 주문 넣습니다",
            "history": "점심 주문 받아요\n김치찌개 2\n제육볶음 1",
        },
        "closing": {
            "title": "월말 마감 체크",
            "items": ("매출 집계 대조", "미수금 목록 정리", "재고 실사표 보관"),
        },
        "reply": {
            "title": "문의 답변 문구",
            "text1": ("안녕하세요. 문의 주신 상품은 오늘 오후 4시 이전 결제 건까지 "
                      "당일 출고됩니다. 도서산간 지역은 하루 이틀 더 걸릴 수 있습니다."),
            "text2": "교환과 반품은 수령 후 7일 이내에 접수해 주세요. ",
            "underlined": "단순 변심은 왕복 배송비가 부과됩니다.",
        },
        # 공지로 올린 메모. ask 의 {a}, {b} 에는 '@이름' 이 들어간다.
        "notice": {
            "title": "사무실 공지",
            "items": ("12월 1일부터 새 출입 카드를 씁니다",
                      "금요일 오후 3시에 소방 점검이 있습니다"),
            "ask": "{a} {b} 회의실 예약표를 확인해 주세요",
        },
        # 위젯이 든 메모: 투표와 D-day. text 의 {me} 에는 '@이름' 이 들어간다.
        "party": {
            "title": "금요일 회식",
            "text": "{me} 투표가 끝나면 식당 예약 부탁해요",
            "question": "회식 메뉴",
            "options": ("삼겹살", "회", "중식"),
            "dday": "회식",
        },
        # 그래프가 든 메모
        "sales": {
            "title": "월별 매출",
            "chart": "매출 (만 원)",
            "labels": ("8월", "9월", "10월", "11월"),
            "series": ("올해", "작년"),
            "text": "11월은 행사 매대 효과로 지난해보다 14% 늘었습니다.",
        },
        # 접힌 모양 그림에 적는 짧은 제목: 쪽지, 가장자리 탭, 아이콘
        "faces": ("주간 회의", "할 일", "점심 주문 받아요"),
        "search": ("주문", "없는 검색어"),
        "quote_file": "C:\\Users\\Public\\Documents\\견적서.xlsx",
        # Excel 에서 복사한 셀 범위와 그것을 붙여넣은 메모
        "sheet": {
            "title": "사무용품 견적", "text": "금요일까지 승인 부탁드립니다",
            "file": "견적서.xlsx", "tab": "Sheet1",
            "ribbon": ("파일", "홈", "삽입", "수식", "데이터"),
            "rows": (
                ("품목", "수량", "금액"),
                ("복사용지", "10", "42,000"),
                ("토너", "2", "76,000"),
                ("서류 봉투", "50", "75,000"),
                ("라벨지", "4", "39,200"),
                ("볼펜", "30", "15,000"),
            ),
            "total": ("합계", "247,200"),
        },
        # 동영상이 든 메모. caption 은 영상 속 자막이다.
        "video": {
            "title": "택배 포장 방법", "text": "깨지기 쉬운 상품은 영상대로 포장하세요",
            "file": "포장 방법.mp4", "caption": "빈 공간을 완충재로 채웁니다",
        },
        # AI 에이전트에 요청한 말과 답, 그 요청으로 생긴 메모
        "agent": {
            "app": 'AI 에이전트',
            "ask": '내일 회의 준비할 일을 메모로 정리하고, 아침 9시에 알려줘',
            "answer": "'회의 준비' 메모를 만들고, 내일 오전 9시에 알림을 설정했습니다.",
            "ask2": '견적서는 출력했어',
            "answer2": "'견적서 출력' 항목에 체크했습니다.",
            "input": '메시지 입력',
            "title": '회의 준비',
            "items": ('회의실 예약 확인', '발표 자료 인쇄', '견적서 출력', '참석자에게 시간 안내'),
        },
        # 슬라이드가 든 메모와 그 발표 자료(표지, 막대 그래프, 차례)
        "slides": {
            "title": "하반기 매장 계획", "text": "목요일까지 의견 남기기",
            "file": "하반기 매장 계획.pdf",
            "pages": (
                ("하반기 매장 계획", "영업팀", None),
                ("월별 매출 목표", "단위 만 원", (
                    ("7월", 420), ("8월", 465), ("9월", 510),
                    ("10월", 488), ("11월", 560), ("12월", 610))),
                ("진열 변경 일정", "", (
                    "8월 1주 입구 행사 매대 확장",
                    "9월 2주 계산대 옆 진열대 교체",
                    "11월 3주 연말 행사 준비",
                )),
            ),
        },
    },
    "en": {
        "people": ("Mia", "Leo", "Emma", "Noah"),
        "folders": ("Work", "Store Remodel", "Personal"),
        "meeting": {
            "title": "Weekly Meeting Notes",
            "items": ("Reply to the new client's quote by Friday",
                      "Confirm the warehouse stock count date",
                      "Courier cutoff moved to 4 PM"),
            "next": "Next meeting: the 25th, 10 AM",
            "edit": ("to 4 PM", "to 3 PM"),
        },
        "todo": {
            "title": "This Week's To-Do",
            "items": ("Send out invoices", "Print shipping labels",
                      "File delivery statements", "Order printer toner",
                      "Book a place for Friday's team dinner"),
            "edit": ("Book a place for Friday's team dinner",
                     "Look for a team dinner place"),
        },
        "plan": {
            "title": "Store Layout Draft",
            "text1": "This plan widens the promo display by the entrance by one section.",
            "text2": ("Weekend visitors are double the weekday count, so the aisle "
                      "in front of the checkout stays clear."),
            "entrance": "Entrance",
            "blocks": ("Checkout", "Shelf A", "Shelf B", "New Items", "Promo", "Storage"),
            "chart": "Visitors by Day",
            "days": ("Mon", "Tue", "Wed", "Thu", "Fri", "Sat", "Sun"),
        },
        "info": {
            "title": "Office Info",
            "links": (("\\\\NAS\\Work", "Shared work folder", True),
                      ("\\\\NAS\\Work\\Contacts.xlsx", "Emergency contacts", False),
                      ("\\\\NAS\\Work\\Policies\\Handbook.pdf", "Employee handbook", False),
                      ("\\\\NAS\\Work\\Forms\\LeaveRequest.docx", "Leave request form", False)),
            "web": "Printer admin page",
            "room": ("To book the meeting room, write ",
                     "your name and time in this note", "."),
        },
        "me": {
            "title": "Personal",
            "items": ("Dentist, Thursday 6:30 PM", "Pick a birthday gift for Mom",
                      "Renew car insurance"),
        },
        "lunch": {
            "title": "Lunch Orders",
            "items": ("Chicken sandwich 2 (Mia, Emma)", "Veggie pasta 1 (Leo)"),
            "note": "Ordering at 11:40",
            "history": "Lunch Orders\nChicken sandwich 2\nVeggie pasta 1",
        },
        "closing": {
            "title": "Month-End Closing",
            "items": ("Reconcile sales totals", "List unpaid invoices",
                      "File the stock count sheet"),
        },
        "reply": {
            "title": "Reply Template",
            "text1": ("Hello. Orders paid before 4 PM today ship the same day. "
                      "Remote areas may take one or two more days."),
            "text2": "Please request exchanges and returns within 7 days of delivery. ",
            "underlined": "Returns for a change of mind are charged round-trip shipping.",
        },
        "notice": {
            "title": "Office Notice",
            "items": ("New access cards start on December 1",
                      "Fire inspection on Friday at 3 PM"),
            "ask": "{a} {b} please check the meeting room schedule",
        },
        "party": {
            "title": "Friday Team Dinner",
            "text": "{me} please book a table once the poll closes",
            "question": "Dinner menu",
            "options": ("Korean BBQ", "Sushi", "Chinese"),
            "dday": "Team dinner",
        },
        "sales": {
            "title": "Monthly Sales",
            "chart": "Sales ($K)",
            "labels": ("Aug", "Sep", "Oct", "Nov"),
            "series": ("This year", "Last year"),
            "text": "November is up 14% from last year thanks to the promo display.",
        },
        "faces": ("Weekly Meeting", "To-Do", "Lunch Orders"),
        "search": ("order", "no such text"),
        "quote_file": "C:\\Users\\Public\\Documents\\Quote.xlsx",
        # Excel 에서 복사한 셀 범위와 그것을 붙여넣은 메모
        "sheet": {
            "title": "Office Supplies Quote", "text": "Please approve by Friday",
            "file": "Quote.xlsx", "tab": "Sheet1",
            "ribbon": ("File", "Home", "Insert", "Formulas", "Data"),
            "rows": (
                ("Item", "Qty", "Amount"),
                ("Paper", "10", "42.00"),
                ("Toner", "2", "76.00"),
                ("Envelopes", "50", "75.00"),
                ("Labels", "4", "39.20"),
                ("Pens", "30", "15.00"),
            ),
            "total": ("Total", "247.20"),
        },
        # 동영상이 든 메모. caption 은 영상 속 자막이다.
        "video": {
            "title": "How to Pack Orders", "text": "Pack fragile items as shown in the video",
            "file": "How to Pack.mp4", "caption": "Fill the gaps with packing paper",
        },
        # 슬라이드가 든 메모와 그 발표 자료(표지, 막대 그래프, 차례)
        "agent": {
            "app": 'AI agent',
            "ask": "Make a note of what to prepare for tomorrow's meeting, and remind me at 9\u00a0a.m.",
            "answer": 'I created the note "Meeting prep" and set a reminder for 9 a.m. tomorrow.',
            "ask2": 'I already printed the price quote',
            "answer2": 'I checked off "Print the price quote".',
            "input": 'Type a message',
            "title": 'Meeting prep',
            "items": ('Confirm the meeting room', 'Print the slides', 'Print the price quote', 'Tell everyone the time'),
        },
        "slides": {
            "title": "Second-Half Store Plan", "text": "Leave your comments by Thursday",
            "file": "Second-Half Store Plan.pdf",
            "pages": (
                ("Second-Half Store Plan", "Sales Team", None),
                ("Monthly Sales Goals", "USD thousands", (
                    ("Jul", 420), ("Aug", 465), ("Sep", 510),
                    ("Oct", 488), ("Nov", 560), ("Dec", 610))),
                ("Display Schedule", "", (
                    "Early August: Expand the entrance display",
                    "Mid-September: Replace the checkout shelves",
                    "Late November: Prepare for year-end events",
                )),
            ),
        },
    },
    "ja": {
        "people": ("美咲", "翔太", "陽菜", "健太"),
        "folders": ("業務", "店舗改装", "個人"),
        "meeting": {
            "title": "週次ミーティングメモ",
            "items": ("新規取引先の見積もりは金曜までに返信",
                      "倉庫の棚卸し日程を確定",
                      "宅配の締め切りを午後4時に変更"),
            "next": "次回の会議は25日 午前10時",
            "edit": ("午後4時に変更", "午後3時"),
        },
        "todo": {
            "title": "今週のやること",
            "items": ("請求書を発行", "宅配の送り状を印刷", "納品書を整理",
                      "プリンターのトナーを注文", "金曜の食事会の店を予約"),
            "edit": ("金曜の食事会の店を予約", "食事会の店を探す"),
        },
        "plan": {
            "title": "売り場レイアウト案",
            "text1": "入口側の特設コーナーを1区画広げます。",
            "text2": "週末の来店客は平日の2倍なので、レジ前の通路を空けます。",
            "entrance": "入口",
            "blocks": ("レジ", "陳列 A", "陳列 B", "新商品", "特設", "倉庫"),
            "chart": "曜日別の来店客",
            "days": ("月", "火", "水", "木", "金", "土", "日"),
        },
        "info": {
            "title": "オフィス情報",
            "links": (("\\\\NAS\\業務", "業務共有フォルダー", True),
                      ("\\\\NAS\\業務\\連絡網.xlsx", "緊急連絡網", False),
                      ("\\\\NAS\\業務\\規程\\就業規則.pdf", "就業規則", False),
                      ("\\\\NAS\\業務\\様式\\休暇届.docx", "休暇届の様式", False)),
            "web": "複合機の管理画面",
            "room": ("会議室の予約は", "このメモに名前と時間", "を書いてください。"),
        },
        "me": {
            "title": "個人メモ",
            "items": ("歯医者の予約 木曜 6時半", "母の誕生日プレゼントを選ぶ",
                      "自動車保険の更新"),
        },
        "lunch": {
            "title": "ランチの注文",
            "items": ("唐揚げ弁当 2（美咲、陽菜）", "焼き魚弁当 1（翔太）"),
            "note": "11時40分に注文します",
            "history": "ランチの注文\n唐揚げ弁当 2\n焼き魚弁当 1",
        },
        "closing": {
            "title": "月末の締めチェック",
            "items": ("売上集計の照合", "未収金リストの整理", "棚卸表の保管"),
        },
        "reply": {
            "title": "お問い合わせ返信の文面",
            "text1": ("お問い合わせありがとうございます。本日午後4時までにご決済いただいた分は"
                      "当日出荷いたします。離島など一部地域は1〜2日多くかかる場合があります。"),
            "text2": "交換と返品は商品到着後7日以内にご連絡ください。",
            "underlined": "お客様都合の場合は往復送料をご負担いただきます。",
        },
        "notice": {
            "title": "オフィスのお知らせ",
            "items": ("12月1日から新しい入館カードを使います",
                      "金曜の午後3時に消防点検があります"),
            "ask": "{a} {b} 会議室の予約表を確認してください",
        },
        "party": {
            "title": "金曜の食事会",
            "text": "{me} 投票が終わったらお店の予約をお願いします",
            "question": "食事会のメニュー",
            "options": ("焼肉", "寿司", "中華"),
            "dday": "食事会",
        },
        "sales": {
            "title": "月別の売上",
            "chart": "売上（万円）",
            "labels": ("8月", "9月", "10月", "11月"),
            "series": ("今年", "昨年"),
            "text": "11月は特設コーナーの効果で昨年より14%増えました。",
        },
        "faces": ("週次ミーティング", "やること", "ランチの注文"),
        "search": ("注文", "ない言葉"),
        "quote_file": "C:\\Users\\Public\\Documents\\見積書.xlsx",
        # Excel 에서 복사한 셀 범위와 그것을 붙여넣은 메모
        "sheet": {
            "title": "事務用品の見積もり", "text": "金曜日までに承認をお願いします",
            "file": "見積書.xlsx", "tab": "Sheet1",
            "ribbon": ("ファイル", "ホーム", "挿入", "数式", "データ"),
            "rows": (
                ("品目", "数量", "金額"),
                ("用紙", "10", "4,200"),
                ("トナー", "2", "7,600"),
                ("封筒", "50", "7,500"),
                ("ラベル", "4", "3,920"),
                ("ペン", "30", "1,500"),
            ),
            "total": ("合計", "24,720"),
        },
        # 동영상이 든 메모. caption 은 영상 속 자막이다.
        "video": {
            "title": "梱包の手順", "text": "割れやすい商品は動画のとおりに梱包",
            "file": "梱包の手順.mp4", "caption": "すき間を緩衝材で埋めます",
        },
        # 슬라이드가 든 메모와 그 발표 자료(표지, 막대 그래프, 차례)
        "agent": {
            "app": 'AI エージェント',
            "ask": '明日の会議の準備をメモにまとめて、朝9時に知らせて',
            "answer": '「会議の準備」のメモを作成し、明日の午前9時に通知を設定しました。',
            "ask2": '見積書はもう印刷したよ',
            "answer2": '「見積書を印刷」にチェックを入れました。',
            "input": 'メッセージを入力',
            "title": '会議の準備',
            "items": ('会議室の予約を確認', '発表資料を印刷', '見積書を印刷', '参加者に時間を連絡'),
        },
        "slides": {
            "title": "下半期の売り場計画", "text": "木曜日までに意見を記入",
            "file": "下半期の売り場計画.pdf",
            "pages": (
                ("下半期の売り場計画", "営業チーム", None),
                ("月別の売上目標", "単位 万円", (
                    ("7月", 420), ("8月", 465), ("9月", 510),
                    ("10月", 488), ("11月", 560), ("12月", 610))),
                ("陳列変更のスケジュール", "", (
                    "8月第1週 入口の催事スペースを拡張",
                    "9月第2週 レジ横の棚を入れ替え",
                    "11月第3週 年末イベントの準備",
                )),
            ),
        },
    },
    "zh-Hans": {
        # 나, 함께 쓰는 두 사람, 예전에 접속했던 사람
        "people": ("王芳", "李明", "张静", "刘洋"),
        "folders": ("工作", "门店改造", "个人"),
        "meeting": {
            "title": "周例会记录",
            "items": ("新客户的报价周五前回复",
                      "确定仓库盘点日期",
                      "快递截单时间改为下午4点"),
            "next": "下次例会定在25日上午10点",
            # (지금 글, 고치기 전 글)
            "edit": ("改为下午4点", "下午3点"),
        },
        "todo": {
            "title": "本周待办",
            "items": ("开发票", "打印快递面单", "整理送货单",
                      "订购打印机硒鼓", "预订周五聚餐的餐厅"),
            "edit": ("预订周五聚餐的餐厅", "找找聚餐的地方"),
        },
        "plan": {
            "title": "门店布局方案",
            "text1": "方案是把入口处的促销台加宽一格。",
            "text2": "周末客流是平时的两倍，收银台前的通道要留出来。",
            "entrance": "入口",
            "blocks": ("收银台", "货架 A", "货架 B", "新品", "促销台", "仓库"),
            "chart": "每日客流",
            "days": ("周一", "周二", "周三", "周四", "周五", "周六", "周日"),
        },
        "info": {
            "title": "办公室信息",
            # (경로, 보이는 글, 폴더인가)
            "links": (("\\\\NAS\\工作", "工作共享文件夹", True),
                      ("\\\\NAS\\工作\\通讯录.xlsx", "紧急联系人", False),
                      ("\\\\NAS\\工作\\制度\\员工手册.pdf", "员工手册", False),
                      ("\\\\NAS\\工作\\表格\\请假单.docx", "请假单模板", False)),
            "web": "打印机管理页面",
            # (앞, 형광펜을 칠한 부분, 뒤)
            "room": ("会议室预约请写在", "这张便签上", "。"),
        },
        "me": {
            "title": "个人备忘",
            "items": ("牙科预约 周四6点半", "挑妈妈的生日礼物", "车险续保"),
        },
        "lunch": {
            "title": "午饭订餐",
            "items": ("黄焖鸡米饭 2（王芳、张静）", "宫保鸡丁饭 1（李明）"),
            "note": "11点40分统一下单",
            "history": "午饭订餐\n黄焖鸡米饭 2\n宫保鸡丁饭 1",
        },
        "closing": {
            "title": "月底结账核对",
            "items": ("核对销售汇总", "整理应收款清单", "保存盘点表"),
        },
        "reply": {
            "title": "客服回复话术",
            "text1": ("您好，您咨询的商品今天下午4点前付款即可当天发货，"
                      "偏远地区会多1到2天。"),
            "text2": "退换货请在签收后7天内申请。",
            "underlined": "非质量问题退换货，来回运费由买家承担。",
        },
        # 공지로 올린 메모. ask 의 {a}, {b} 에는 '@이름' 이 들어간다.
        "notice": {
            "title": "办公室通知",
            "items": ("12月1日起启用新门禁卡",
                      "周五下午3点消防检查"),
            "ask": "{a} {b} 请看一下会议室预约表",
        },
        # 위젯이 든 메모: 투표와 D-day. text 의 {me} 에는 '@이름' 이 들어간다.
        "party": {
            "title": "周五聚餐",
            "text": "{me} 投票结束后麻烦订个位子",
            "question": "聚餐吃什么",
            "options": ("烤肉", "日料", "火锅"),
            "dday": "聚餐",
        },
        # 그래프가 든 메모
        "sales": {
            "title": "月度销售额",
            "chart": "销售额（千元）",
            "labels": ("8月", "9月", "10月", "11月"),
            "series": ("今年", "去年"),
            "text": "11月受促销台带动，同比增长14%。",
        },
        # 접힌 모양 그림에 적는 짧은 제목: 쪽지, 가장자리 탭, 아이콘
        "faces": ("周例会", "待办", "午饭订餐"),
        "search": ("订", "找不到的词"),
        "quote_file": "C:\\Users\\Public\\Documents\\报价单.xlsx",
        # Excel 에서 복사한 셀 범위와 그것을 붙여넣은 메모
        "sheet": {
            "title": "办公用品报价", "text": "请在周五前审批",
            "file": "报价单.xlsx", "tab": "Sheet1",
            "ribbon": ("文件", "开始", "插入", "公式", "数据"),
            "rows": (
                ("品名", "数量", "金额"),
                ("复印纸", "10", "210"),
                ("硒鼓", "2", "380"),
                ("信封", "50", "400"),
                ("标签纸", "4", "196"),
                ("签字笔", "30", "60"),
            ),
            "total": ("合计", "1,246"),
        },
        # 동영상이 든 메모. caption 은 영상 속 자막이다.
        "video": {
            "title": "打包方法", "text": "易碎商品请按视频中的方法打包",
            "file": "打包方法.mp4", "caption": "用缓冲材料填满空隙",
        },
        # 슬라이드가 든 메모와 그 발표 자료(표지, 막대 그래프, 차례)
        "agent": {
            "app": 'AI 智能体',
            "ask": '把明天会议要准备的事整理成便签，早上9点提醒我',
            "answer": '已新建“会议准备”便签，并设置了明天上午9点的提醒。',
            "ask2": '报价单已经打印好了',
            "answer2": '已勾选“打印报价单”。',
            "input": '输入消息',
            "title": '会议准备',
            "items": ('确认会议室预订', '打印演示资料', '打印报价单', '通知参会人员时间'),
        },
        "slides": {
            "title": "下半年门店计划", "text": "请在周四前留下意见",
            "file": "下半年门店计划.pdf",
            "pages": (
                ("下半年门店计划", "销售部", None),
                ("月度销售目标", "单位 万元", (
                    ("7月", 420), ("8月", 465), ("9月", 510),
                    ("10月", 488), ("11月", 560), ("12月", 610))),
                ("陈列调整安排", "", (
                    "8月第1周 扩大入口活动展台",
                    "9月第2周 更换收银台旁货架",
                    "11月第3周 准备年末活动",
                )),
            ),
        },
    },
    "zh-Hant": {
        # 나, 함께 쓰는 두 사람, 예전에 접속했던 사람
        "people": ("陳怡君", "林志豪", "黃雅婷", "張宇翔"),
        "folders": ("工作", "門市改裝", "個人"),
        "meeting": {
            "title": "週會紀錄",
            "items": ("新客戶報價週五前回覆",
                      "確認倉庫盤點日期",
                      "宅配收件截止改為下午4點"),
            "next": "下次週會 25日上午10點",
            # (지금 글, 고치기 전 글)
            "edit": ("改為下午4點", "下午3點"),
        },
        "todo": {
            "title": "本週待辦",
            "items": ("開發票", "列印宅配單", "整理出貨單",
                      "訂購印表機碳粉匣", "預訂週五聚餐餐廳"),
            "edit": ("預訂週五聚餐餐廳", "找聚餐的餐廳"),
        },
        "plan": {
            "title": "門市配置草案",
            "text1": "這版是把入口旁的促銷區再加寬一格。",
            "text2": "週末來客數是平日的兩倍，收銀台前的走道要淨空。",
            "entrance": "入口",
            "blocks": ("收銀台", "貨架 A", "貨架 B", "新品", "促銷區", "倉庫"),
            "chart": "每日來客數",
            "days": ("週一", "週二", "週三", "週四", "週五", "週六", "週日"),
        },
        "info": {
            "title": "辦公室資訊",
            # (경로, 보이는 글, 폴더인가)
            "links": (("\\\\NAS\\工作", "工作共用資料夾", True),
                      ("\\\\NAS\\工作\\通訊錄.xlsx", "緊急聯絡人", False),
                      ("\\\\NAS\\工作\\規章\\工作規則.pdf", "工作規則", False),
                      ("\\\\NAS\\工作\\表單\\請假單.docx", "請假單範本", False)),
            "web": "印表機管理頁面",
            # (앞, 형광펜을 칠한 부분, 뒤)
            "room": ("會議室預約請寫在", "這張便利貼上", "。"),
        },
        "me": {
            "title": "個人備忘",
            "items": ("牙醫預約 週四6點半", "挑媽媽的生日禮物", "汽車保險續保"),
        },
        "lunch": {
            "title": "中午訂便當",
            "items": ("雞腿便當 2（陳怡君、黃雅婷）", "排骨便當 1（林志豪）"),
            "note": "11:40 統一訂餐",
            "history": "中午訂便當\n雞腿便當 2\n排骨便當 1",
        },
        "closing": {
            "title": "月底結帳清單",
            "items": ("核對營業額", "整理應收帳款", "保存盤點表"),
        },
        "reply": {
            "title": "客服回覆範本",
            "text1": ("您好，詢問的商品於今天下午4點前完成付款即可當日出貨，"
                      "離島地區需多1到2天。"),
            "text2": "退換貨請於收到商品後7天內申請。",
            "underlined": "因個人因素換貨，來回運費需自行負擔。",
        },
        # 공지로 올린 메모. ask 의 {a}, {b} 에는 '@이름' 이 들어간다.
        "notice": {
            "title": "辦公室公告",
            "items": ("12月1日起改用新門禁卡",
                      "週五下午3點消防檢查"),
            "ask": "{a} {b} 請確認一下會議室預約表",
        },
        # 위젯이 든 메모: 투표와 D-day. text 의 {me} 에는 '@이름' 이 들어간다.
        "party": {
            "title": "週五聚餐",
            "text": "{me} 投票結束後麻煩幫忙訂位",
            "question": "聚餐吃什麼",
            "options": ("燒肉", "火鍋", "熱炒"),
            "dday": "聚餐",
        },
        # 그래프가 든 메모
        "sales": {
            "title": "每月營業額",
            "chart": "營業額（千元）",
            "labels": ("8月", "9月", "10月", "11月"),
            "series": ("今年", "去年"),
            "text": "11月靠促銷區帶動，比去年同期成長14%。",
        },
        # 접힌 모양 그림에 적는 짧은 제목: 쪽지, 가장자리 탭, 아이콘
        "faces": ("週會", "待辦", "中午訂便當"),
        "search": ("訂", "找不到的詞"),
        "quote_file": "C:\\Users\\Public\\Documents\\報價單.xlsx",
        # Excel 에서 복사한 셀 범위와 그것을 붙여넣은 메모
        "sheet": {
            "title": "辦公用品報價", "text": "請在週五前核准",
            "file": "報價單.xlsx", "tab": "工作表1",
            "ribbon": ("檔案", "常用", "插入", "公式", "資料"),
            "rows": (
                ("品名", "數量", "金額"),
                ("影印紙", "10", "990"),
                ("碳粉匣", "2", "1,780"),
                ("信封", "50", "1,750"),
                ("標籤紙", "4", "920"),
                ("原子筆", "30", "300"),
            ),
            "total": ("合計", "5,740"),
        },
        # 동영상이 든 메모. caption 은 영상 속 자막이다.
        "video": {
            "title": "包裝方法", "text": "易碎商品請依影片中的方式包裝",
            "file": "包裝方法.mp4", "caption": "用緩衝材填滿空隙",
        },
        # 슬라이드가 든 메모와 그 발표 자료(표지, 막대 그래프, 차례)
        "agent": {
            "app": 'AI 代理',
            "ask": '把明天會議要準備的事整理成便利貼，早上9點提醒我',
            "answer": '已新增「會議準備」便利貼，並設定了明天上午9點的提醒。',
            "ask2": '報價單已經印好了',
            "answer2": '已勾選「列印報價單」。',
            "input": '輸入訊息',
            "title": '會議準備',
            "items": ('確認會議室預約', '列印簡報資料', '列印報價單', '通知與會者時間'),
        },
        "slides": {
            "title": "下半年門市計畫", "text": "請在週四前留下意見",
            "file": "下半年門市計畫.pdf",
            "pages": (
                ("下半年門市計畫", "業務部", None),
                ("每月銷售目標", "單位 萬元", (
                    ("7月", 420), ("8月", 465), ("9月", 510),
                    ("10月", 488), ("11月", 560), ("12月", 610))),
                ("陳列調整時程", "", (
                    "8月第1週 擴大入口活動展台",
                    "9月第2週 更換收銀台旁貨架",
                    "11月第3週 準備年末活動",
                )),
            ),
        },
    },
    "es": {
        # 나, 함께 쓰는 두 사람, 예전에 접속했던 사람
        "people": ("Lucía", "Javier", "Sofía", "Diego"),
        "folders": ("Trabajo", "Reformas", "Personal"),
        "meeting": {
            "title": "Reunión semanal",
            # 메모 폭에 한 줄씩 들어가는 길이(바탕화면 장면에서 메모가 넘치지 않게).
            "items": ("Enviar cotización el viernes",
                      "Fijar fecha de inventario",
                      "Corte de envíos a las 16:00"),
            "next": "Próxima reunión el día 25 a las 10:00",
            # (지금 글, 고치기 전 글)
            "edit": ("a las 16:00", "a las 15:00"),
        },
        "todo": {
            "title": "Tareas de esta semana",
            "items": ("Emitir facturas", "Imprimir etiquetas de envío",
                      "Ordenar comprobantes", "Hacer pedido de tóner",
                      "Reservar cena del viernes"),
            "edit": ("Reservar cena del viernes",
                     "Buscar restaurante para la cena"),
        },
        "plan": {
            "title": "Propuesta de distribución",
            "text1": "La propuesta amplía un módulo la zona de promociones de la entrada.",
            "text2": ("El fin de semana viene el doble de clientes, así que dejamos "
                      "libre el pasillo de la caja."),
            "entrance": "Entrada",
            "blocks": ("Caja", "Estante A", "Estante B", "Novedades", "Promociones",
                       "Almacén"),
            "chart": "Visitas por día",
            "days": ("Lun", "Mar", "Mié", "Jue", "Vie", "Sáb", "Dom"),
        },
        "info": {
            "title": "Datos de la oficina",
            # (경로, 보이는 글, 폴더인가)
            "links": (("\\\\NAS\\Trabajo", "Carpeta compartida", True),
                      ("\\\\NAS\\Trabajo\\Contactos.xlsx", "Contactos de emergencia", False),
                      ("\\\\NAS\\Trabajo\\Normativa\\ReglamentoInterno.pdf",
                       "Reglamento interno", False),
                      ("\\\\NAS\\Trabajo\\Formularios\\SolicitudVacaciones.docx",
                       "Formulario de vacaciones", False)),
            "web": "Panel de la impresora",
            # (앞, 형광펜을 칠한 부분, 뒤)
            "room": ("Para reservar la sala, escribe ",
                     "tu nombre y la hora en esta nota", "."),
        },
        "me": {
            "title": "Personal",
            "items": ("Dentista el jueves a las 18:30", "Regalo de cumpleaños de mamá",
                      "Renovar el seguro del coche"),
        },
        "lunch": {
            "title": "Pedido de comida",
            "items": ("Ensalada César 2 (Lucía, Sofía)", "Pasta boloñesa 1 (Javier)"),
            "note": "Hago el pedido a las 13:30",
            "history": "Pedido de comida\nEnsalada César 2\nPasta boloñesa 1",
        },
        "closing": {
            "title": "Cierre de mes",
            "items": ("Cuadrar el total de ventas", "Listar cobros pendientes",
                      "Archivar la hoja de inventario"),
        },
        "reply": {
            "title": "Plantilla de respuesta",
            "text1": ("Hola. Los pedidos pagados hoy antes de las 16:00 se envían el mismo "
                      "día. Las zonas alejadas pueden tardar uno o dos días más."),
            "text2": "Solicite cambios y devoluciones en los 14 días siguientes a la entrega. ",
            "underlined": "Si cambia de opinión, el envío de la devolución corre por su cuenta.",
        },
        # 공지로 올린 메모. ask 의 {a}, {b} 에는 '@이름' 이 들어간다.
        "notice": {
            "title": "Avisos de la oficina",
            "items": ("Nuevas tarjetas de acceso desde el 1 de diciembre",
                      "Revisión de extintores el viernes a las 15:00"),
            "ask": "{a} {b} por favor, revisar la agenda de la sala de reuniones",
        },
        # 위젯이 든 메모: 투표와 D-day. text 의 {me} 에는 '@이름' 이 들어간다.
        "party": {
            "title": "Cena del viernes",
            "text": "{me} cuando cierre la votación, ¿reservas mesa?",
            "question": "¿Qué cenamos?",
            "options": ("Parrillada", "Sushi", "Comida china"),
            "dday": "Cena del equipo",
        },
        # 그래프가 든 메모
        "sales": {
            "title": "Ventas mensuales",
            "chart": "Ventas (miles)",
            "labels": ("Ago", "Sep", "Oct", "Nov"),
            "series": ("Este año", "Año pasado"),
            "text": "Noviembre sube un 14% sobre el año pasado gracias a las promociones.",
        },
        # 접힌 모양 그림에 적는 짧은 제목: 쪽지, 가장자리 탭, 아이콘
        "faces": ("Reunión semanal", "Tareas", "Pedido de comida"),
        "search": ("pedido", "texto inexistente"),
        "quote_file": "C:\\Users\\Public\\Documents\\Cotización.xlsx",
        # Excel 에서 복사한 셀 범위와 그것을 붙여넣은 메모
        "sheet": {
            "title": "Pedido de material", "text": "Hay que aprobarlo antes del viernes",
            "file": "Pedido.xlsx", "tab": "Hoja1",
            "ribbon": ("Archivo", "Inicio", "Insertar", "Fórmulas", "Datos"),
            "rows": (
                ("Artículo", "Cant.", "Importe"),
                ("Papel A4", "10", "42,00"),
                ("Tóner", "2", "76,00"),
                ("Sobres", "50", "75,00"),
                ("Etiquetas", "4", "39,20"),
                ("Bolígrafos", "30", "15,00"),
            ),
            "total": ("Total", "247,20"),
        },
        # 동영상이 든 메모. caption 은 영상 속 자막이다.
        "video": {
            "title": "Cómo embalar pedidos", "text": "Embala los artículos frágiles como en el vídeo",
            "file": "Cómo embalar.mp4", "caption": "Rellena los huecos con papel",
        },
        # 슬라이드가 든 메모와 그 발표 자료(표지, 막대 그래프, 차례)
        "agent": {
            "app": 'Agente de IA',
            "ask": 'Anota lo que hay que preparar para la reunión de mañana y avísame a las 9',
            "answer": 'He creado la nota «Preparar la reunión» y un recordatorio para mañana a las 9:00.',
            "ask2": 'El presupuesto ya está impreso',
            "answer2": 'He marcado «Imprimir el presupuesto».',
            "input": 'Escribe un mensaje',
            "title": 'Preparar la reunión',
            "items": ('Confirmar la sala', 'Imprimir la presentación', 'Imprimir el presupuesto', 'Avisar a los asistentes'),
        },
        "slides": {
            "title": "Plan de la tienda", "text": "Deja tus comentarios antes del jueves",
            "file": "Plan de la tienda.pdf",
            "pages": (
                ("Plan de la tienda", "Equipo de ventas", None),
                ("Objetivos de ventas", "miles de euros", (
                    ("jul", 420), ("ago", 465), ("sept", 510),
                    ("oct", 488), ("nov", 560), ("dic", 610))),
                ("Cambios en la exposición", "", (
                    "Agosto: ampliar el expositor de la entrada",
                    "Septiembre: cambiar los estantes de la caja",
                    "Noviembre: preparar la campaña navideña",
                )),
            ),
        },
    },
}


def for_language(lang: str) -> dict:
    return DEMO.get(lang, DEMO["ko"])
