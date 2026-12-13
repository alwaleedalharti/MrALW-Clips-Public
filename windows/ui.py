"""MrALW Clip's Windows presentation. All transport stays in app/core."""
import base64
from datetime import datetime

from PySide6.QtCore import Qt, QSize, QTimer, QVariantAnimation, QEasingCurve
from PySide6.QtGui import QPixmap, QIcon, QFont, QPalette
from PySide6.QtWidgets import (QWidget, QLabel, QVBoxLayout, QHBoxLayout, QGridLayout,
    QScrollArea, QStackedWidget, QComboBox, QLineEdit, QListWidget, QListWidgetItem,
    QAbstractItemView, QSizePolicy, QButtonGroup, QLayout, QMenu)
from design import (COLORS, MOTION, MotionButton, Toggle, ComboBox, Surface, ImageCanvas,
                    TransferPath, PhoneArtwork, PairingArtwork, TransferDelegate, Symbol, stylesheet, palette_tokens, icon)
from native import accessibility_preferences, apply_chrome
from motion import PageShade, NavigationMarker, MotionList, TIMING
import settings

PAGES = [("لوحة النقل", "التقط. انقل. أكمل عملك.", "home"),
         ("السجل المؤقت", "صور جلستك الحالية، قبل انتهاء صلاحيتها.", "history"),
         ("الأجهزة", "اتصال محلي موثوق، دون حساب أو خادم سحابي.", "phone"),
         ("ربط جهاز", "خطوات قليلة، ثم يصبح النقل جزءًا من عملك.", "plus"),
         ("الإعدادات", "اضبط النقل والمظهر وسلوك الخلفية.", "settings")]


class DesktopUI:
    def label(self, text, role=None):
        w=QLabel(text); w.setWordWrap(True); w.setMinimumWidth(0)
        w.setTextFormat(Qt.TextFormat.PlainText)
        if role: w.setProperty("role",role)
        w.setSizePolicy(QSizePolicy.Policy.Preferred,QSizePolicy.Policy.Preferred)
        return w

    def button(self,text,action,primary=False,symbol=None):
        b=MotionButton(text,self,symbol,primary); b.clicked.connect(action); self.buttons.append(b); return b

    def card(self,layout,elevated=False):
        layout.setContentsMargins(16,16,16,16); layout.setSpacing(8)
        return Surface(layout,elevated)

    def page(self):
        w=QWidget(); w.setObjectName("page"); layout=QVBoxLayout(w)
        layout.setSizeConstraint(QLayout.SizeConstraint.SetMinAndMaxSize)
        layout.setContentsMargins(0,0,0,8); layout.setSpacing(16)
        scroll=QScrollArea(); scroll.setWidgetResizable(True); scroll.setWidget(w)
        scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        self.pages.append(scroll); self.stack.addWidget(scroll); return w,layout

    def setting_row(self,layout,title,description,control):
        panel=QWidget(); panel.setObjectName("setting_row"); row=QGridLayout(panel)
        row.setContentsMargins(0,12,0,12); row.setHorizontalSpacing(12); row.setVerticalSpacing(8)
        symbol="image" if "المظهر" in title else "clock" if "صلاحية" in title else "history" if "سعة" in title else "desktop" if "تشغيل" in title or "×" in title else "copy" if "حافظة" in title else "bell" if "إشعارات" in title else "settings"
        row.addWidget(Symbol(self,symbol,24,"muted"),0,0)
        copy=QVBoxLayout(); copy.setSpacing(4); heading=self.label(title,"rowtitle"); heading.setBuddy(control)
        copy.addWidget(heading); copy.addWidget(self.label(description,"caption")); row.addLayout(copy,0,1)
        row.setColumnStretch(1,1); control.setAccessibleName(title); control.setAccessibleDescription(description)
        row.addWidget(control,0,2,Qt.AlignmentFlag.AlignVCenter)
        if not isinstance(control,Toggle):
            control.setMinimumWidth(170); control.setMaximumWidth(250)
            self.setting_rows.append((row,control))
        layout.addWidget(panel)

    def combo(self,options,value):
        w=ComboBox(self)
        for name,data in options: w.addItem(name,data)
        w.setCurrentIndex(w.findData(value)); self.combos.append(w); return w

    def build_ui(self):
        self.buttons=[]; self.toggles=[]; self.pages=[]; self.setting_rows=[]; self.combos=[]; self.tokens=COLORS[self.preferences["theme"]].copy()
        self.platform_reduce,self.high_contrast,self.platform_solid=accessibility_preferences()
        self.system_palette=QPalette(QApplication_instance().palette())
        shell=QWidget(); shell.setObjectName("shell"); root=QHBoxLayout(shell)
        root.setContentsMargins(0,0,0,0); root.setSpacing(0)
        self.sidebar=QWidget(); self.sidebar.setObjectName("sidebar"); self.sidebar.setFixedWidth(238)
        side=QVBoxLayout(self.sidebar); side.setContentsMargins(14,24,14,16); side.setSpacing(8)
        brand=QHBoxLayout(); mark=QLabel(); mark.setPixmap(self.windowIcon().pixmap(44,44)); brand.addWidget(mark)
        self.brand_name=self.label("MrALW Clip","section"); brand.addWidget(self.brand_name,1); side.addLayout(brand)
        self.brand_caption=self.label("مساحة عملك، متصلة.","muted"); side.addWidget(self.brand_caption); side.addSpacing(20)
        self.nav_group=QButtonGroup(self); self.nav_group.setExclusive(True); self.nav=[]
        for index in (0,1,2,4):
            title,_,symbol=PAGES[index]
            b=self.button(title,lambda checked=False,i=index:self.navigate(i),symbol=symbol)
            b.setCheckable(True); b.setProperty("nav",True); self.nav_group.addButton(b,index)
            side.addWidget(b); self.nav.append((index,b,title))
        self.nav[0][1].setChecked(True); side.addStretch(1)
        self.nav_marker=NavigationMarker(self,self.sidebar,[b for _,b,_ in self.nav])
        bottom=QVBoxLayout(); mini=QHBoxLayout(); mini.addWidget(PhoneArtwork(self,True)); mini_copy=QVBoxLayout(); self.side_state=self.label("الاتصال متوقف","eyebrow"); mini_copy.addWidget(self.side_state)
        self.side_device=self.label(self.preferences["device_name"]); mini_copy.addWidget(self.side_device); mini.addLayout(mini_copy,1); bottom.addLayout(mini)
        self.side_hint=self.label("شبكة محلية • TLS","muted"); bottom.addWidget(self.side_hint)
        self.manage_button=self.button("إدارة الجهاز",lambda:self.navigate(2),symbol="phone"); bottom.addWidget(self.manage_button)
        self.side_card=self.card(bottom); side.addWidget(self.side_card)
        self.side_version=self.label("WINDOWS  /  "+settings.VERSION,"muted"); side.addWidget(self.side_version)
        root.addWidget(self.sidebar)
        main=QWidget(); main.setObjectName("transparent"); self.main_layout=QVBoxLayout(main)
        self.main_layout.setContentsMargins(28,24,28,16); self.main_layout.setSpacing(16)
        header=QHBoxLayout(); titles=QVBoxLayout(); titles.setSpacing(5)
        self.page_title=self.label(PAGES[0][0],"title"); self.page_title.setWordWrap(False); self.page_title.setFocusPolicy(Qt.FocusPolicy.StrongFocus)
        self.page_subtitle=self.label(PAGES[0][1],"muted"); titles.addWidget(self.page_title); titles.addWidget(self.page_subtitle)
        header.addLayout(titles,1)
        self.network_badge=self.label("LAN  /  TLS","eyebrow"); header.addWidget(self.network_badge)
        self.pair_button=self.button("ربط جهاز",lambda:self.navigate(3),symbol="plus"); header.addWidget(self.pair_button)
        self.main_layout.addLayout(header)
        self.status=self.label("ابدأ الاتصال، ثم التقط صورة جديدة بـ Win + Shift + S."); self.status.setObjectName("feedback")
        self.status.setAccessibleName("حالة العملية")
        self.stack=QStackedWidget(); self.main_layout.addWidget(self.stack,1)
        self.build_dashboard(); self.build_history(); self.build_devices(); self.build_pairing(); self.build_settings()
        footer=QHBoxLayout(); self.connection_label=self.label("الاتصال متوقف","muted"); self.connection_label.hide(); footer.addWidget(self.status,1)
        self.quit_button=self.button("خروج كامل",self.quit,symbol="open"); self.quit_button.setProperty("quiet",True)
        footer.addWidget(self.quit_button); self.main_layout.addLayout(footer)
        root.addWidget(main,1); self.setCentralWidget(shell)
        self.fade_effect = PageShade(self.stack, self)
        self.page_animation=QVariantAnimation(self); self.page_animation.setDuration(MOTION["page"])
        self.page_animation.valueChanged.connect(self.fade_effect.setOpacity); self.page_animation.setEasingCurve(QEasingCurve.Type.OutCubic)
        self.settings_fade=self.fade_effect
        self.settings_animation=QVariantAnimation(self); self.settings_animation.setDuration(TIMING['settings'])
        self.settings_animation.setEasingCurve(QEasingCurve.Type.OutCubic); self.settings_animation.valueChanged.connect(self.fade_effect.setOpacity)
        self.adapt_timer=QTimer(self); self.adapt_timer.setSingleShot(True); self.adapt_timer.setInterval(25)
        self.adapt_timer.timeout.connect(self.adapt_layout)

    def card_heading(self,layout,title,symbol,action=None):
        row=QHBoxLayout(); row.setSpacing(10); row.addWidget(Symbol(self,symbol))
        row.addWidget(self.label(title,"section"),1)
        if action: row.addWidget(action)
        layout.addLayout(row)

    def build_dashboard(self):
        _,layout=self.page()
        top=QHBoxLayout(); top.setSpacing(8)
        self.start_button=self.button("بدء الاتصال",self.toggle_server,True,"play"); top.addWidget(self.start_button)
        self.pause_button=self.button("إيقاف الالتقاط",self.toggle_pause,symbol="pause"); top.addWidget(self.pause_button)
        self.manual_button=self.button("إرسال صورة الحافظة",lambda:self.clipboard_changed(force=True),symbol="copy")
        top.addWidget(self.manual_button); top.addStretch(1); layout.addLayout(top)
        self.dashboard_grid=QGridLayout(); self.dashboard_grid.setSpacing(12); layout.addLayout(self.dashboard_grid)
        preview=QVBoxLayout()
        self.image_stage=self.label("لا توجد صورة"); self.image_stage.setObjectName("status")
        self.card_heading(preview,"آخر لقطة شاشة","bolt",self.image_stage)
        self.image_preview=ImageCanvas(self); preview.addWidget(self.image_preview,1)
        metadata=QHBoxLayout(); copy=QVBoxLayout(); copy.setSpacing(4)
        self.image_name=self.label("التقط بـ Win + Shift + S","rowtitle"); copy.addWidget(self.image_name)
        self.detail=self.label("صور مؤقتة؛ الحفظ على القرص باختيارك.","caption"); copy.addWidget(self.detail)
        metadata.addLayout(copy,1)
        self.image_target=self.label("المستلم: —","caption"); metadata.addWidget(self.image_target,1)
        preview.addLayout(metadata)
        self.preview_actions=QGridLayout(); self.preview_actions.setSpacing(6); self.image_buttons=[]
        for title,symbol,action in [("نسخ","copy",self.copy_selected),("حفظ","save",self.save_selected),("إعادة إرسال","resend",self.resend_selected),("فتح الصورة","open",self.open_selected),("حذف","delete",self.delete_selected)]:
            b=self.button(title,action,symbol=symbol); b.setAccessibleName(title+" الصورة المحددة")
            if symbol=="delete": b.setProperty("danger",True)
            self.image_buttons.append(b)
        preview.addLayout(self.preview_actions); self.preview_card=self.card(preview,True); self.preview_card.setSizePolicy(QSizePolicy.Policy.Preferred,QSizePolicy.Policy.Maximum)
        self.right_column=QWidget(); self.right_column.setObjectName("transparent"); right=QVBoxLayout(self.right_column)
        right.setContentsMargins(0,0,0,0); right.setSpacing(12)
        device=QVBoxLayout()
        manage=self.button("إدارة",lambda:self.navigate(2),symbol="arrow"); manage.setProperty("quiet",True)
        self.card_heading(device,"الجهاز المتصل","phone",manage)
        details=QHBoxLayout(); details.setSpacing(16); self.phone_artwork=PhoneArtwork(self); details.addWidget(self.phone_artwork)
        device_copy=QVBoxLayout(); device_copy.setSpacing(8)
        self.device_name=self.label(self.preferences["device_name"],"section"); device_copy.addWidget(self.device_name)
        self.device_state=self.label("غير متصل"); self.device_state.setObjectName("status"); device_copy.addWidget(self.device_state)
        self.device_network=self.label("الشبكة المحلية • اتصال مشفّر","caption")
        net=QHBoxLayout(); net.addWidget(Symbol(self,"wifi",26,"accent")); net.addWidget(self.device_network,1); device_copy.addLayout(net)
        self.device_ready=self.label("ابدأ الاتصال لانتظار الهاتف.","caption")
        ready=QHBoxLayout(); ready.addWidget(Symbol(self,"lock",26,"accent")); ready.addWidget(self.device_ready,1); device_copy.addLayout(ready)
        device_copy.addWidget(self.button("إدارة الاتصال",lambda:self.navigate(2),symbol="resend")); details.addLayout(device_copy,1)
        device.addLayout(details); self.transfer_path=TransferPath(self); self.transfer_path.setFixedHeight(72); device.addWidget(self.transfer_path)
        right.addWidget(self.card(device,True))
        quick=QVBoxLayout(); self.card_heading(quick,"تحكم سريع","settings")
        self.quick_auto=self.toggle("النقل التلقائي",not self.preferences["manual_send"])
        self.quick_monitor=self.toggle("مراقبة صور الحافظة",self.preferences["monitor_clipboard"])
        self.quick_notify=self.toggle("إشعارات Windows",self.preferences["notifications"])
        self.quick_grid=QGridLayout(); self.quick_grid.setSpacing(8); self.quick_tiles=[]
        for title,description,control,symbol in (("النقل التلقائي","أرسل الصور الجديدة فورًا.",self.quick_auto,"bolt"),("مراقبة الحافظة","صور فقط، دون قراءة النص.",self.quick_monitor,"copy"),("إشعارات Windows","تنبيه عند تأكيد الوصول.",self.quick_notify,"bell")):
            body=QVBoxLayout(); head=QHBoxLayout(); head.addWidget(Symbol(self,symbol,20,"accent")); head.addStretch(); head.addWidget(control)
            body.addLayout(head); body.addWidget(self.label(title,"rowtitle")); body.addWidget(self.label(description,"caption")); tile=self.card(body); body.setContentsMargins(10,10,10,10); body.setSpacing(5); self.quick_tiles.append(tile)
        pair=QVBoxLayout(); pair.addWidget(self.button("ربط هاتف جديد",lambda:self.navigate(3),symbol="plus")); pair.addWidget(self.label("QR على الشبكة نفسها.","caption")); pair_card=self.card(pair); pair.setContentsMargins(10,10,10,10); self.quick_tiles.append(pair_card)
        quick.addLayout(self.quick_grid); self.quick_card=self.card(quick); right.addWidget(self.quick_card)
        self.quick_auto.toggled.connect(lambda value:self.quick_preference("manual_send",not value))
        self.quick_monitor.toggled.connect(lambda value:self.quick_preference("monitor_clipboard",value))
        self.quick_notify.toggled.connect(lambda value:self.quick_preference("notifications",value))
        session=QVBoxLayout(); self.card_heading(session,"معلومات الجلسة","clock")
        self.stats_grid=QGridLayout(); self.stats_grid.setSpacing(8); self.stat_tiles=[]
        self.capture_count=self.label("0","metric"); self.delivery_count=self.label("0","metric"); self.last_delivery=self.label("—","rowtitle")
        for number,title,symbol in ((self.capture_count,"صور جُهّزت","image"),(self.delivery_count,"وصول مؤكّد","check"),(self.last_delivery,"آخر وصول","clock")):
            col=QVBoxLayout(); row=QHBoxLayout(); row.addWidget(Symbol(self,symbol,20,"accent")); row.addWidget(self.label(title,"caption"),1)
            col.addLayout(row); col.addWidget(number); stat=self.card(col); col.setContentsMargins(10,10,10,10); col.setSpacing(5); self.stat_tiles.append(stat)
        session.addLayout(self.stats_grid); right.addWidget(self.card(session)); right.addStretch()
        recent=QVBoxLayout(); all_history=self.button("كل السجل",lambda:self.navigate(1),symbol="arrow"); all_history.setProperty("quiet",True)
        self.card_heading(recent,"عمليات النقل الأخيرة","clock",all_history)
        self.history=self.make_list(False); self.history.setObjectName("recent_history"); self.history.setIconSize(QSize(82,46)); self.history.setMinimumHeight(100)
        self.history.setMaximumHeight(252); recent.addWidget(self.history)
        self.recent_empty=self.label("ابدأ الاتصال، ثم التقط بـ Win + Shift + S. تظهر صورك المؤقتة هنا.","muted"); recent.addWidget(self.recent_empty)
        self.recent_card=self.card(recent)
        layout.addWidget(self.label("محلي ومشفّر • الصور في الذاكرة فقط • لا يوجد حفظ تلقائي","caption"))
        layout.addStretch()

    def make_list(self,gallery=True):
        w=MotionList(self); w.setSelectionMode(QAbstractItemView.SelectionMode.SingleSelection)
        w.setViewMode(QListWidget.ViewMode.IconMode if gallery else QListWidget.ViewMode.ListMode)
        w.setResizeMode(QListWidget.ResizeMode.Adjust); w.setMovement(QListWidget.Movement.Static)
        w.setIconSize(QSize(140,82)); w.setGridSize(QSize(190,168))
        w.setWordWrap(True); w.setSpacing(4); w.setAccessibleName("صور السجل المؤقت")
        w.setMouseTracking(True); w.setItemDelegate(TransferDelegate(self,not gallery,w))
        w.setContextMenuPolicy(Qt.ContextMenuPolicy.CustomContextMenu); w.customContextMenuRequested.connect(lambda pos,target=w:self.history_context_menu(target,pos))
        w.currentItemChanged.connect(self.select_history); w.itemDoubleClicked.connect(lambda _:self.open_selected())
        return w

    def history_context_menu(self,target,pos):
        entry=target.itemAt(pos) or target.currentItem()
        if entry is None: return
        target.setCurrentItem(entry); self.select_history(entry)
        if not self.action_selection_available(): return
        menu=QMenu(self)
        original = self.selected
        commands = {}
        for title,symbol,callback in (("فتح الصورة","open",self.open_selected),("نسخ الصورة","copy",self.copy_selected),("حفظ الصورة","save",self.save_selected),("إعادة إرسال","resend",self.resend_selected),("حذف من السجل","delete",self.delete_selected)):
            action=menu.addAction(icon(symbol,self.tokens["danger"] if symbol=="delete" else self.tokens["muted"]),title)
            commands[action] = callback
            if symbol=="resend": action.setEnabled(self.server is not None and not self.paused)
        chosen = menu.exec(target.viewport().mapToGlobal(pos))
        if chosen in commands:
            if self.selected == original and self.action_selection_available():
                commands[chosen]()
            else:
                self.status.setText("تغيّرت الصورة المحددة. اختر الصورة مجددًا.")
        menu.deleteLater()

    def build_history(self):
        _,layout=self.page(); tools=QGridLayout(); tools.setSpacing(12)
        self.search=QLineEdit(); self.search.setPlaceholderText("ابحث عن لقطة أو وقت أو اسم عرض الهاتف")
        self.search.setAccessibleName("البحث في السجل المؤقت"); self.search.addAction(icon("search",self.tokens["muted"]),QLineEdit.ActionPosition.LeadingPosition)
        self.search.setClearButtonEnabled(True); tools.addWidget(self.search,0,0,1,3)
        self.sort=self.combo([("الأحدث أولًا","new"),("الأقدم أولًا","old"),("الأكبر حجمًا","size")],"new")
        self.filter=self.combo([("كل الحالات","all"),("وصلت للهاتف","received"),("بانتظار الوصول","pending")],"all")
        self.view=self.combo([("معرض الصور","gallery"),("قائمة مفصلة","list")],"gallery")
        for n,(title,c) in enumerate((("الترتيب",self.sort),("حالة النقل",self.filter),("العرض",self.view))):
            c.setAccessibleName(title); col=QVBoxLayout(); l=self.label(title,"caption"); l.setBuddy(c); col.addWidget(l); col.addWidget(c); tools.addLayout(col,1,n)
        layout.addWidget(self.card(tools)); self.history_grid=QGridLayout(); self.history_grid.setSpacing(16)
        gallery=QVBoxLayout(); row=QHBoxLayout(); row.addWidget(Symbol(self,"grid")); row.addWidget(self.label("صور الجلسة","section"),1)
        self.history_count=self.label("0 صور","caption"); row.addWidget(self.history_count); gallery.addLayout(row)
        self.history_list=self.make_list(); self.history_list.setMinimumHeight(540); gallery.addWidget(self.history_list,1)
        self.history_empty=self.label("لا توجد صور مؤقتة. التقط صورة جديدة لتظهر هنا.","muted"); gallery.addWidget(self.history_empty)
        self.history_clear=self.button("مسح السجل المؤقت",self.confirm_clear,symbol="delete"); self.history_clear.setProperty("danger",True); gallery.addWidget(self.history_clear)
        self.history_gallery_card=self.card(gallery)
        preview=QVBoxLayout(); self.card_heading(preview,"معاينة الصورة","image")
        self.history_preview=ImageCanvas(self); self.history_preview.setMinimumHeight(220); self.history_preview.setMaximumHeight(280); preview.addWidget(self.history_preview)
        self.history_image_name=self.label("اختر صورة من السجل","rowtitle"); preview.addWidget(self.history_image_name)
        self.history_metadata=self.label("الأبعاد والحجم وتوقيت الالتقاط تظهر هنا.","caption"); preview.addWidget(self.history_metadata)
        self.history_target=self.label("المستلم: —","caption"); preview.addWidget(self.history_target)
        self.history_stage=self.label("لا توجد صورة محددة"); self.history_stage.setObjectName("status"); preview.addWidget(self.history_stage)
        actions=QGridLayout(); actions.setSpacing(8); self.history_image_buttons=[]
        for n,(title,symbol,action) in enumerate((("فتح الصورة","open",self.open_selected),("إعادة إرسال","resend",self.resend_selected),("نسخ","copy",self.copy_selected),("حفظ","save",self.save_selected),("حذف الصورة","delete",self.delete_selected))):
            button=self.button(title,action,symbol=symbol); self.history_image_buttons.append(button); actions.addWidget(button,n//2,n%2)
            if symbol=="delete": button.setProperty("danger",True)
        self.history_open,self.history_resend=self.history_image_buttons[:2]
        preview.addLayout(actions); self.card_heading(preview,"معلومات إضافية","info")
        self.history_info=self.label("الصور في الذاكرة فقط. الحفظ على القرص باختيارك.","caption")
        self.history_info.setTextInteractionFlags(Qt.TextInteractionFlag.TextSelectableByMouse | Qt.TextInteractionFlag.TextSelectableByKeyboard); preview.addWidget(self.history_info)
        preview.addStretch(); self.history_preview_card=self.card(preview,True); layout.addLayout(self.history_grid)
        layout.addWidget(self.label("حتى ٥ صور مؤقتة حسب إعداداتك؛ لا يتغير عمرها عند إعادة الإرسال.","caption")); layout.addStretch()
        self.search.textChanged.connect(self.rebuild_history); self.sort.currentIndexChanged.connect(self.rebuild_history)
        self.filter.currentIndexChanged.connect(self.rebuild_history); self.view.currentIndexChanged.connect(self.change_history_view)

    def info_line(self,layout,symbol,title,description,color="accent"):
        row=QHBoxLayout(); row.setSpacing(12); row.addWidget(Symbol(self,symbol,28,color)); copy=QVBoxLayout(); copy.setSpacing(3)
        copy.addWidget(self.label(title,"rowtitle")); description_label=self.label(description,"caption"); copy.addWidget(description_label)
        row.addLayout(copy,1); layout.addLayout(row); return description_label

    def build_devices(self):
        _,layout=self.page(); self.device_grid=QGridLayout(); self.device_grid.setSpacing(16)
        active=QVBoxLayout(); self.device_summary=self.label("غير متصل"); self.device_summary.setObjectName("status")
        self.card_heading(active,"اتصال الهاتف","phone",self.device_summary)
        body=QHBoxLayout(); body.setSpacing(18); artwork=PhoneArtwork(self); artwork.setFixedSize(154,294); body.addWidget(artwork)
        copy=QVBoxLayout(); copy.setSpacing(14); self.device_management_name=self.label(self.preferences["device_name"],"section"); copy.addWidget(self.device_management_name)
        copy.addWidget(self.label("اسم عرض محلي تختاره لهذا الكمبيوتر","caption"))
        self.device_address=self.info_line(copy,"wifi","الشبكة المحلية","لم يبدأ الاتصال بعد.")
        self.device_readiness=self.info_line(copy,"lock","اتصال مشفّر ومثبت بالبصمة","افتح تطبيق الآيفون ليصل هذا الكمبيوتر.")
        self.info_line(copy,"clipboard","صورك فقط","لا يقرأ نصوص الحافظة، ولا يحفظ الصور تلقائيًا.","blue")
        copy.addStretch(); body.addLayout(copy,1); active.addLayout(body)
        row=QHBoxLayout(); self.reconnect_button=self.button("إعادة تشغيل الاتصال",self.start,symbol="resend"); row.addWidget(self.reconnect_button)
        row.addWidget(self.button("فحص الاتصال",self.diagnose,symbol="wifi")); active.addLayout(row)
        alias=QVBoxLayout(); alias.addWidget(self.label("اسم عرض الهاتف","rowtitle")); self.device_alias=QLineEdit(self.preferences["device_name"])
        self.device_alias.setMaxLength(64); self.device_alias.setAccessibleName("اسم عرض الهاتف المحلي")
        aliasrow=QHBoxLayout(); aliasrow.addWidget(self.device_alias,1); aliasrow.addWidget(self.button("حفظ الاسم",self.save_device_name,symbol="check")); alias.addLayout(aliasrow)
        active.addLayout(alias); self.device_active_card=self.card(active,True)
        self.device_aux=QWidget(); self.device_aux.setObjectName("transparent"); aux=QVBoxLayout(self.device_aux); aux.setContentsMargins(0,0,0,0); aux.setSpacing(16)
        pair=QVBoxLayout(); self.card_heading(pair,"ربط هاتف","plus")
        pair.addWidget(self.label("افتح MrALW Clip على الآيفون، ثم امسح رمز هذا الكمبيوتر من الإعدادات.","muted"))
        self.info_line(pair,"wifi","١ · نفس الشبكة","Wi-Fi أو Ethernet ضمن الشبكة المحلية.","blue")
        self.info_line(pair,"qr","٢ · امسح الرمز","افتح صفحة الربط لعرض QR الخاص.","blue")
        self.info_line(pair,"check","٣ · تحقق من البصمة","قارن بصمة الاتصال قبل اعتماد الربط.","blue")
        pair.addWidget(self.button("فتح صفحة الربط",lambda:self.navigate(3),True,"plus")); aux.addWidget(self.card(pair))
        diagnostics=QVBoxLayout(); self.card_heading(diagnostics,"حالة الاتصال والتشخيص","wifi")
        self.connection_diagnostic=self.label("ابدأ الاتصال لعرض عنوان الاستماع والجلسات.","muted"); diagnostics.addWidget(self.connection_diagnostic)
        diagnostics.addWidget(self.label("لا يجزم البرنامج بحالة جدار الحماية أو صلاحية الشبكة على الهاتف؛ استخدم فحص الاتصال للإرشادات.","caption"))
        diagnostics.addWidget(self.button("فحص الحالة",self.diagnose,symbol="info")); aux.addWidget(self.card(diagnostics)); aux.addStretch()
        sessions=QVBoxLayout(); self.card_heading(sessions,"جلسات الربط","phone")
        self.session_summary=self.label("لا توجد جلسات متصلة.","muted"); sessions.addWidget(self.session_summary)
        sessions.addWidget(self.label("الربط الحالي يستخدم رمزًا مشتركًا. لا تتوفر قائمة مستقلة بأسماء الهواتف أو بطارياتها.","caption"))
        self.identity_label=self.label("بصمة الهوية متاحة بعد بدء الاتصال.","caption"); sessions.addWidget(self.identity_label)
        revoke=self.button("إبطال رمز الربط لجميع الأجهزة",self.revoke,symbol="delete"); revoke.setProperty("danger",True); sessions.addWidget(revoke)
        self.device_sessions_card=self.card(sessions); layout.addLayout(self.device_grid); layout.addStretch()

    def build_pairing(self):
        _,layout=self.page(); grid=QHBoxLayout(); grid.setSpacing(16)
        self.pair_instructions=QWidget(); self.pair_instructions.setObjectName("transparent"); left=QVBoxLayout(self.pair_instructions); left.setContentsMargins(0,0,0,0); left.setSpacing(16)
        illustration=QVBoxLayout(); self.card_heading(illustration,"كمبيوترك وآيفونك، متصلان","link")
        illustration.addWidget(self.label("نفس الشبكة • نقل محلي • دون حساب","caption")); illustration.addWidget(PairingArtwork(self)); left.addWidget(self.card(illustration,True))
        instructions=QVBoxLayout(); self.card_heading(instructions,"اتبع هذه الخطوات","list")
        for number,title,description,symbol in (("١","افتح التطبيق على الآيفون","تأكد من اتصال الجهازين بالشبكة المحلية نفسها.","phone"),("٢","ابدأ الاتصال على Windows","اختر عنوان الكمبيوتر الصحيح، ثم أظهر رمز الربط.","desktop"),("٣","امسح QR وقارن البصمة","من إعدادات الآيفون امسح الرمز وقارن بصمة الربط قبل التأكيد.","qr")):
            self.info_line(instructions,symbol,number+" · "+title,description,"blue")
        left.addWidget(self.card(instructions)); left.addStretch(); grid.addWidget(self.pair_instructions,5)
        pair=QVBoxLayout(); self.card_heading(pair,"رمز الربط الخاص","qr")
        pair.addWidget(self.label("عنوان IPv4 المحلي للكمبيوتر","rowtitle"))
        self.host=ComboBox(self); self.host.setEditable(True); self.host.setLayoutDirection(Qt.LayoutDirection.LeftToRight)
        self.host.setAccessibleName("عنوان IPv4 المحلي للكمبيوتر"); self.populate_hosts(); pair.addWidget(self.host)
        self.host_error=self.label("اختر IPv4 محليًا من شبكة Wi-Fi أو Ethernet.","caption"); pair.addWidget(self.host_error)
        self.qr=QLabel("الرمز مخفي"); self.qr.setAlignment(Qt.AlignmentFlag.AlignCenter); self.qr.setMinimumSize(0,280); self.qr.setObjectName("qr_panel")
        self.qr.setAccessibleName("رمز QR الخاص بالربط"); pair.addWidget(self.qr)
        self.show_qr=self.toggle("إظهار رمز الربط الخاص",False); self.setting_row(pair,"إظهار QR","رمز خاص؛ يمنح صلاحية استقبال الصور. أخفه بعد الربط.",self.show_qr); self.show_qr.toggled.connect(self.display_qr)
        self.pin=self.label("ابدأ الاتصال لعرض البصمة","caption"); self.pin.setTextInteractionFlags(Qt.TextInteractionFlag.TextSelectableByMouse | Qt.TextInteractionFlag.TextSelectableByKeyboard); pair.addWidget(self.pin)
        self.pair_start_button=self.button("بدء الاتصال وعرض الرمز",self.start_pairing,True,"qr"); pair.addWidget(self.pair_start_button); pair.addWidget(self.button("تحديث عناوين الشبكة",self.populate_hosts,symbol="resend"))
        state=QVBoxLayout(); row=QHBoxLayout(); self.pair_state_icon=Symbol(self,"clock",28,"accent"); row.addWidget(self.pair_state_icon)
        self.pair_state=self.label("بانتظار بدء الاتصال.","rowtitle"); row.addWidget(self.pair_state,1); state.addLayout(row)
        self.pair_state_description=self.label("عند اتصال الهاتف يظهر تأكيد هنا.","caption"); state.addWidget(self.pair_state_description)
        state.addWidget(self.button("مساعدة في الاتصال",self.diagnose,symbol="help")); pair.addWidget(self.card(state))
        self.pair_form=self.card(pair,True); grid.addWidget(self.pair_form,4); self.pair_grid=grid; layout.addLayout(grid); layout.addStretch()

    def toggle(self,name,on):
        w=Toggle(name,self,on); self.toggles.append(w); return w

    def build_settings(self):
        _,layout=self.page(); self.preference_widgets={}; self.settings_cards=[]
        self.settings_selector=self.combo([(name,n) for n,name in enumerate(("عام","النقل والحافظة","الإشعارات","المظهر والحركة","التشغيل والخلفية","الخصوصية","حول التطبيق"))],0)
        self.settings_selector.setAccessibleName("قسم الإعدادات"); layout.addWidget(self.settings_selector)
        self.settings_grid=QHBoxLayout(); self.settings_grid.setSpacing(12)
        nav_body=QVBoxLayout(); nav_body.setSpacing(6); self.settings_nav=[]; self.settings_group=QButtonGroup(self); self.settings_group.setExclusive(True)
        self.settings_stack=QStackedWidget(); self.settings_stack.setObjectName("transparent")
        self.settings_sections=[("عام","إعدادات أساسية للاتصال.","settings",[("auto_connect","بدء الاتصال عند فتح البرنامج","ينتظر الهاتف؛ لا يرسل صورة قديمة من الحافظة.")]),
            ("النقل والحافظة","الإرسال والسجل المؤقت.","copy",[("manual_send","الإرسال اليدوي فقط","تُجهّز الصورة بالزر أو Ctrl + Shift + Enter داخل النافذة."),("monitor_clipboard","مراقبة صور الحافظة","لا يقرأ نص الحافظة ولا يفتح الملفات المنسوخة.")]),
            ("الإشعارات","التنبيهات وتأكيد الوصول.","bell",[("notifications","إشعارات Windows","وصول الصورة والتنبيه الأول عند الإخفاء بجانب الساعة.")]),
            ("المظهر والحركة","الألوان والنص والحركة.","image",[("reduce_motion","تقليل الحركة","يلغي الحركة؛ يُحترم إعداد Windows أيضًا."),("materials","خامات Windows","خامة عنوان النافذة حيث يدعمها النظام؛ المحتوى معتم.")]),
            ("التشغيل والخلفية","بدء التشغيل وسلوك الإغلاق.","desktop",[("auto_start","تسجيل التطبيق في بدء تشغيل Windows","عند تسجيل دخولك فقط. إذا عطّلته في إدارة المهام، أعد تمكينه من هناك."),("start_minimized","بدء التشغيل مخفيًا","عند تشغيل Windows؛ الوصول من الأيقونة بجانب الساعة.")]),
            ("الخصوصية","صورك وهوية الربط.","lock",[]),
            ("حول التطبيق","الإصدار والاختصارات.","open",[])]
        for n,(title,description,symbol,rows) in enumerate(self.settings_sections):
            b=self.button(title,lambda checked=False,i=n:self.select_settings(i),symbol=symbol); b.setCheckable(True); b.setProperty("settingnav",True)
            b.setAccessibleDescription(description); self.settings_group.addButton(b,n); nav_body.addWidget(b); self.settings_nav.append(b)
            content=QVBoxLayout(); self.card_heading(content,title,symbol); content.addWidget(self.label(description,"muted"))
            for key,name,description in rows:
                control=self.toggle(name,self.preferences[key]); self.preference_widgets[key]=control; self.setting_row(content,name,description,control)
            if n==0:
                guide=QVBoxLayout(); guide.addWidget(self.label("التقط. انقل. أكمل.","section"))
                guide.addWidget(self.label("التقط بـ Win + Shift + S. مع تشغيل الاتصال ومراقبة الحافظة، تصل الصورة إلى الآيفون عبر الشبكة المحلية.","muted"))
                content.addWidget(self.card(guide))
                connection=QHBoxLayout(); connection.addWidget(Symbol(self,"wifi",28,"accent"))
                self.settings_connection=self.label("الاتصال متوقف","rowtitle"); connection.addWidget(self.settings_connection,1)
                connection.addWidget(self.button("إدارة الربط",lambda:self.navigate(3),symbol="plus")); content.addLayout(connection)
                content.addWidget(self.label("خصوصيتك أولًا: دون حساب أو خدمة سحابية، ودون حفظ تلقائي للصور على الكمبيوتر.","muted"))
            if n==1:
                for key,name,options,description in (("ttl","صلاحية الصور الجديدة",[("دقيقة واحدة",60),("٥ دقائق",300),("١٥ دقيقة",900)],"التغيير لا يطيل عمر الصور الموجودة."),("capacity","سعة السجل المؤقت",[("آخر صورة فقط",1),("آخر ٣ صور",3),("آخر ٥ صور",5)],"في الذاكرة فقط، حتى ٢٤ MiB إجمالًا.")):
                    c=self.combo(options,self.preferences[key]); self.preference_widgets[key]=c; self.setting_row(content,name,description,c)
            if n==3:
                for key,name,options,description in (("theme","المظهر",[("داكن","dark"),("فاتح","light")],"هوية واحدة بتباين مستقل لكل وضع."),("text_scale","حجم النص",[("عادي · 100%",100),("أكبر · 115%",115),("كبير · 130%",130)],"حجم النص داخل التطبيق؛ تكبير Windows يُطبق أيضًا.")):
                    c=self.combo(options,self.preferences[key]); self.preference_widgets[key]=c; self.setting_row(content,name,description,c)
            if n==4:
                self.startup_status = self.label("غير مسجّل في بدء التشغيل.", "muted")
                content.addWidget(self.startup_status)
                content.addWidget(self.button("فتح تطبيقات بدء التشغيل في Windows", self.open_startup_apps, symbol="open"))
                c=self.combo([("إخفاء بجانب الساعة","tray"),("تصغير لشريط المهام","minimize"),("خروج كامل","quit")],self.preferences["close_action"])
                self.preference_widgets["close_action"]=c; self.setting_row(content,"عند الضغط على ×","الإخفاء أو التصغير يبقيان النقل يعمل؛ الخروج الكامل يوقفه.",c)
            if n==5:
                content.addWidget(self.label("اتصال TLS مثبت بالبصمة. رمز الربط محفوظ بـ DPAPI. الصور لا تُحفظ تلقائيًا وتُمسح عند إيقاف النقل أو الالتقاط، أو انتهاء صلاحيتها.","muted"))
                content.addWidget(self.button("مسح الصور المؤقتة",self.confirm_clear,symbol="delete"))
            if n==6:
                content.addWidget(self.label("Windows "+settings.VERSION+"  •  متوافق مع iPhone 0.2.2","section"))
                content.addWidget(self.label("Ctrl + Shift + Enter للإرسال اليدوي · Ctrl + C لنسخ الصورة · Ctrl + S للحفظ · Ctrl + O للفتح · Alt + 1…4 للتنقل.","muted"))
                content.addWidget(self.button("فتح مجلد سجلات التشغيل",self.open_diagnostics,symbol="folder"))
                content.addWidget(self.button("تحميل التحديثات من GitHub",self.open_updates,symbol="open"))
            content.addStretch(); card=self.card(content,True); self.settings_cards.append(card); self.settings_stack.addWidget(card)
        nav_body.addStretch(); self.settings_nav_card=self.card(nav_body); self.settings_nav_card.setFixedWidth(214)
        self.settings_marker=NavigationMarker(self,self.settings_nav_card,self.settings_nav)
        self.settings_grid.addWidget(self.settings_nav_card); self.settings_grid.addWidget(self.settings_stack,1); layout.addLayout(self.settings_grid)
        save=QHBoxLayout(); self.settings_note=self.label("التغييرات تُطبق عند الحفظ. التحكم السريع يُحفظ مباشرة.","muted"); save.addWidget(self.settings_note,1)
        save.addWidget(self.button("حفظ الإعدادات",self.save_preferences,True,"check")); layout.addLayout(save); layout.addStretch()
        self.settings_nav[0].setChecked(True); self.settings_selector.currentIndexChanged.connect(self.select_settings)
        self.close_choice=self.preference_widgets["close_action"]; self.auto_start=self.preference_widgets["auto_start"]
        self.start_minimized=self.preference_widgets["start_minimized"]; self.auto_connect=self.preference_widgets["auto_connect"]
        self.manual=self.preference_widgets["manual_send"]; self.ttl=self.preference_widgets["ttl"]; self.capacity=self.preference_widgets["capacity"]; self.theme=self.preference_widgets["theme"]

    def select_settings(self,index):
        if index == 4 and hasattr(self, "auto_start"):
            self.refresh_startup()
        changed=index!=self.settings_stack.currentIndex()
        self.page_animation.stop()
        self.settings_animation.stop(); self.settings_fade.setOpacity(1)
        self.settings_stack.setCurrentIndex(index)
        self.settings_selector.blockSignals(True); self.settings_selector.setCurrentIndex(index); self.settings_selector.blockSignals(False)
        for n,b in enumerate(self.settings_nav): b.setChecked(n==index); b.recolor()
        self.settings_marker.select(self.settings_nav[index],animate=changed)
        # Hidden settings pages cannot inflate the visible page's size hint.
        for n,card in enumerate(self.settings_cards):
            card.setSizePolicy(QSizePolicy.Policy.Preferred,QSizePolicy.Policy.Preferred if n==index else QSizePolicy.Policy.Ignored)
        self.settings_stack.adjustSize(); self.settings_stack.updateGeometry()
        self.pages[4].verticalScrollBar().setValue(0)
        if changed and self.motion_allowed() and self.settings_stack.isVisible():
            self.settings_animation.setStartValue(.88); self.settings_animation.setEndValue(1.); self.settings_animation.start()

    def motion_allowed(self):
        return not (self.recovery or self.preferences["reduce_motion"] or self.platform_reduce or self.high_contrast) and self.isVisible() and not self.isMinimized()

    def settle_motion(self):
        self.page_animation.stop(); self.fade_effect.setOpacity(1)
        self.settings_animation.stop(); self.settings_fade.setOpacity(1)
        self.nav_marker.settle(); self.settings_marker.settle()
        for canvas in (self.image_preview,self.history_preview):
            canvas.animation.stop(); canvas.progress=1; canvas.update()
        self.transfer_path.finish_receipt()
        self.transfer_path.pulse_animation.stop(); self.transfer_path.pulse=0
        for control in self.toggles+self.buttons+self.combos: control.settle_motion()
        for view in (self.history,self.history_list): view.settle_motion()

    def navigate(self,index):
        if index == 4 and self.settings_stack.currentIndex() == 4:
            self.refresh_startup()
        changed=index!=self.stack.currentIndex()
        self.page_animation.stop(); self.fade_effect.setOpacity(1); self.stack.setCurrentIndex(index)
        self.settings_animation.stop(); self.settings_fade.setOpacity(1)
        self.page_title.setText(PAGES[index][0]); self.page_subtitle.setText(PAGES[index][1]); self.pair_button.setVisible(index!=3)
        for i,b,_ in self.nav: b.setChecked(i==(2 if index==3 else index)); b.recolor()
        self.nav_marker.select(next(b for i,b,_ in self.nav if i==(2 if index==3 else index)),animate=changed)
        self.page_title.setFocus(Qt.FocusReason.OtherFocusReason)
        if changed and self.motion_allowed(): self.page_animation.setStartValue(.82); self.page_animation.setEndValue(1.0); self.page_animation.start()

    def apply_theme(self):
        self.tokens=palette_tokens(self.system_palette) if self.high_contrast else COLORS[self.preferences["theme"]].copy()
        base=max(10.5,self.base_font_size); pt=base*self.preferences["text_scale"]/100
        self.setStyleSheet(stylesheet(self.tokens,pt)); self.setFont(QFont("Segoe UI",round(pt)))
        self.page_title.setMinimumHeight(self.page_title.fontMetrics().height()+6)
        for b in self.buttons: b.recolor()
        for action,symbol in getattr(self,"tray_icons",[]): action.setIcon(icon(symbol,self.tokens["muted"]))
        for t in self.toggles: t.update()
        for w in self.findChildren(Symbol)+self.findChildren(PhoneArtwork)+self.findChildren(PairingArtwork): w.update()
        if not self.recovery:
            apply_chrome(self,self.preferences["theme"]=="dark",self.preferences["materials"] and not self.high_contrast and not self.platform_solid)
        if not self.motion_allowed(): self.settle_motion()
        self.adapt_timer.start(); self.image_preview.update(); self.history_preview.update(); self.history_list.viewport().update(); self.history.viewport().update(); self.transfer_path.update()

    def adapt_layout(self):
        self.page_title.ensurePolished(); self.page_title.setMinimumHeight(self.page_title.fontMetrics().height()+12)
        compact=self.width()/(self.preferences["text_scale"]/100)<1020
        stacked=self.width()<1180 or self.preferences["text_scale"]>115
        layout_key = (compact, stacked, self.preferences["text_scale"], self.preferences["theme"])
        if getattr(self, "_layout_key", None) == layout_key:
            if self.show_qr.isChecked():
                self.display_qr()
            return
        self._layout_key = layout_key
        self.sidebar.setFixedWidth(76 if compact else 238)
        for w in (self.brand_name,self.brand_caption,self.side_card,self.side_version): w.setVisible(not compact)
        for _,b,title in self.nav: b.setText("" if compact else title); b.setMinimumHeight(48)
        self.network_badge.setVisible(not compact)
        margins=16 if compact else 28; self.main_layout.setContentsMargins(margins,20,margins,16)
        for w in (self.preview_card,self.right_column,self.recent_card): self.dashboard_grid.removeWidget(w)
        self.dashboard_grid.setColumnStretch(0,3); self.dashboard_grid.setColumnStretch(1,0 if stacked else 2)
        self.dashboard_grid.addWidget(self.preview_card,0,0,1,2 if stacked else 1)
        self.dashboard_grid.addWidget(self.recent_card,1,0,1,2 if stacked else 1)
        self.dashboard_grid.addWidget(self.right_column,2 if stacked else 0,0 if stacked else 1,1 if stacked else 2,2 if stacked else 1)
        self.image_preview.setMinimumHeight(250 if not stacked else 260); self.image_preview.setMaximumHeight(290 if not stacked else 360)
        for b in self.image_buttons: self.preview_actions.removeWidget(b)
        cols=3 if stacked else 5
        for n,b in enumerate(self.image_buttons): self.preview_actions.addWidget(b,n//cols,n%cols)
        self.pair_grid.setDirection(QHBoxLayout.Direction.TopToBottom if stacked else QHBoxLayout.Direction.LeftToRight)
        for w in (self.history_gallery_card,self.history_preview_card): self.history_grid.removeWidget(w)
        self.history_grid.setColumnStretch(0,3); self.history_grid.setColumnStretch(1,0 if stacked else 2)
        self.history_grid.addWidget(self.history_gallery_card,0,0,1,2 if stacked else 1)
        self.history_grid.addWidget(self.history_preview_card,1 if stacked else 0,0 if stacked else 1,1,2 if stacked else 1)
        for w in (self.device_active_card,self.device_aux,self.device_sessions_card): self.device_grid.removeWidget(w)
        self.device_grid.setColumnStretch(0,3); self.device_grid.setColumnStretch(1,0 if stacked else 2)
        self.device_grid.addWidget(self.device_active_card,0,0,1,2 if stacked else 1)
        self.device_grid.addWidget(self.device_aux,2 if stacked else 0,0 if stacked else 1,1 if stacked else 2,2 if stacked else 1)
        self.device_grid.addWidget(self.device_sessions_card,1,0,1,2 if stacked else 1)
        if self.show_qr.isChecked(): self.display_qr()
        factor=self.preferences["text_scale"]/100
        self.history.setGridSize(QSize()); self.history.setMinimumHeight(round(96*factor)); self.history.setMaximumHeight(round(260*factor))
        tile_cols=1 if self.preferences["text_scale"]>115 else 2
        for tile in self.quick_tiles: self.quick_grid.removeWidget(tile)
        for n,tile in enumerate(self.quick_tiles): self.quick_grid.addWidget(tile,n//tile_cols,n%tile_cols)
        for tile in self.stat_tiles: self.stats_grid.removeWidget(tile)
        for n,tile in enumerate(self.stat_tiles): self.stats_grid.addWidget(tile,0,n)
        self.settings_nav_card.setVisible(not compact); self.settings_selector.setVisible(compact)
        for row,control in self.setting_rows:
            row.removeWidget(control); control.setMaximumWidth(16777215 if compact else 250)
            row.addWidget(control,1 if compact else 0,1 if compact else 2,1,2 if compact else 1)
        self.select_settings(self.settings_stack.currentIndex())
        if self.view.currentData()=="gallery": self.history_list.setGridSize(QSize(round(200*factor),round(270*factor)))

    def change_history_view(self):
        gallery=self.view.currentData()=="gallery"
        self.history_list.setViewMode(QListWidget.ViewMode.IconMode if gallery else QListWidget.ViewMode.ListMode)
        factor=self.preferences["text_scale"]/100
        self.history_list.setGridSize(QSize(round(200*factor),round(270*factor)) if gallery else QSize())
        self.history_list.setIconSize(QSize(140,82) if gallery else QSize(96,64)); self.rebuild_history()

    def rebuild_history(self,*_):
        query=self.search.text().strip().casefold(); data=list(self.records.items())
        key=self.sort.currentData(); data.sort(key=lambda r:r[1]["bytes"] if key=="size" else r[1]["order"],reverse=key!="old")
        for target,recent in ((self.history,True),(self.history_list,False)):
            target.blockSignals(True); target.clear()
            rows=sorted(self.records.items(),key=lambda r:r[1]["order"],reverse=True) if recent else data
            for iid,record in rows:
                stage=record.get("stage","pending")
                hay=(record["name"]+" "+record["time"]+" "+self.preferences["device_name"]).casefold()
                if not recent and ((query and query not in hay) or (self.filter.currentData()=="received" and stage=="pending") or (self.filter.currentData()=="pending" and stage!="pending")): continue
                label=("✓ وصلت" if stage!="pending" else "بانتظار الهاتف")
                copy=(record["name"]+"   ·   "+record["time"]+"\n"+self.preferences["device_name"]+"   ·   "+label) if recent else (record["name"]+"\n"+record["time"]+"\n"+label+"\n"+self.preferences["device_name"])
                entry=QListWidgetItem(QIcon(record["thumb"]),copy)
                entry.setToolTip(record["name"]+"\n"+self.preferences["device_name"]+" · "+label)
                entry.setData(Qt.ItemDataRole.UserRole,iid)
                if recent: entry.setSizeHint(QSize(180,round(72*self.preferences["text_scale"]/100)))
                elif self.view.currentData()=="list": entry.setSizeHint(QSize(180,round(94*self.preferences["text_scale"]/100)))
                else: entry.setSizeHint(QSize(round(200*self.preferences["text_scale"]/100),round(270*self.preferences["text_scale"]/100)))
                target.addItem(entry)
                if iid==self.selected: target.setCurrentItem(entry)
            target.blockSignals(False)
        self.history.setMinimumHeight(round((min(3,self.history.count())*72+12)*self.preferences["text_scale"]/100))
        self.recent_empty.setVisible(self.history.count()==0); self.history.setVisible(self.history.count()>0)
        self.history_empty.setVisible(self.history_list.count()==0)
        self.history_empty.setText("لا توجد نتائج لهذا البحث أو الفلتر." if self.records and self.history_list.count()==0 else "لا توجد صور مؤقتة. اختر حفظًا صريحًا للاحتفاظ بصورة على القرص.")
        self.history_count.setText(str(self.history_list.count())+" صور متاحة")
        self.update_history_actions()

    def update_history_actions(self):
        entry=self.history_list.currentItem()
        matches = entry is not None and entry.data(Qt.ItemDataRole.UserRole) == self.selected
        item = self.store.fetch(self.selected) if matches else None
        record = self.records.get(self.selected)
        available = bool(item and item["type"] == "image" and record)
        self.history_open.setEnabled(available); self.history_resend.setEnabled(available and self.server is not None and not self.paused)
        for button in self.history_image_buttons:
            button.setEnabled(available and (button.symbol!="resend" or self.server is not None and not self.paused))
        self.history_clear.setEnabled(bool(self.records))
        self.render_history_preview(item if available else None, record)

    def render_history_preview(self, item, record):
        if item is None:
            self.history_preview.clear(); self.history_preview.setText("اختر صورة متاحة من السجل")
            self.history_image_name.setText("لا توجد صورة محددة"); self.history_metadata.setText("ابحث أو غيّر الفلتر لعرض صور الجلسة.")
            self.history_target.setText("المستلم: —"); self.history_stage.setText("غير متاحة"); self.history_info.setText("صور مؤقتة في الذاكرة فقط."); self.history_preview_key=None; return
        if getattr(self,"history_preview_key",None)!=self.selected:
            pix=QPixmap(); pix.loadFromData(base64.b64decode(item["png"]))
            self.history_preview.setPixmap(pix.scaled(1280,720,Qt.AspectRatioMode.KeepAspectRatio,Qt.TransformationMode.SmoothTransformation)); self.history_preview_key=self.selected
        self.history_image_name.setText(record["name"])
        self.history_metadata.setText(f"\u2066{item['width']} × {item['height']} px\u2069  ·  \u2066{record['bytes']/1024:.0f} KiB\u2069  ·  "+record["time"])
        self.history_target.setText("المستلم: "+self.preferences["device_name"])
        stage=record.get("stage","pending"); self.history_stage.setText("✓ نُسخت على الهاتف" if stage=="copied" else "✓ وصلت للهاتف" if stage=="received" else "بانتظار إقرار الوصول")
        remaining=max(0,int(item["remaining"]))
        self.history_info.setText("PNG • "+str(record["bytes"])+" بايت\nمتبقي "+str(remaining//60)+":"+str(remaining%60).zfill(2)+"\nمعرّف الصورة: "+self.selected[:16]+"\nالحفظ على القرص باختيارك فقط.")

    def render_selected(self,new_image=False):
        item=self.store.fetch(self.selected); record=self.records.get(self.selected)
        available=item["type"]=="image" and record is not None
        self.update_history_actions()
        for b in self.image_buttons: b.setEnabled(available and (b.symbol!="resend" or (self.server is not None and not self.paused)))
        if not available:
            self.preview_key=None; self.image_preview.clear(); self.image_preview.setText("صورتك القادمة تبدأ هنا")
            self.image_name.setText("التقط بـ Win + Shift + S"); self.image_stage.setText("لا توجد صورة")
            self.detail.setText("صور مؤقتة في الذاكرة؛ الحفظ على القرص باختيارك فقط."); self.image_target.setText("المستلم: —"); return
        if self.preview_key!=self.selected:
            pix=QPixmap(); pix.loadFromData(base64.b64decode(item["png"]))
            # Retain a bounded presentation bitmap, never five full-size images.
            self.image_preview.setPixmap(pix.scaled(1920,1080,Qt.AspectRatioMode.KeepAspectRatio,Qt.TransformationMode.SmoothTransformation),new_image)
            self.preview_key=self.selected
        remaining=int(item["remaining"]); stage=record.get("stage","pending")
        self.image_name.setText(record["name"]+"  ·  "+record["time"])
        self.image_stage.setText("✓ نُسخت على الهاتف" if stage=="copied" else "✓ وصلت للهاتف" if stage=="received" else "بانتظار الوصول")
        self.detail.setText(f"\u2066{item['width']} × {item['height']} px\u2069  ·  \u2066{record['bytes']/1024:.0f} KiB\u2069  ·  متبقي \u2066{remaining//60}:{remaining%60:02d}\u2069")
        self.image_target.setText("المستلم: "+self.preferences["device_name"]+(" · اسم عرض محلي" if stage=="pending" else ""))

    def refresh_presentation(self,state):
        connections=state.get("connections",0)
        text="جاري بدء الاتصال…" if self.start_pending else "الالتقاط متوقف" if self.paused and self.server else "متصل" if connections else "بانتظار الهاتف" if self.server else "الاتصال متوقف"
        self.side_state.setText(text); self.device_state.setText(text); self.device_summary.setText(text); self.settings_connection.setText(text)
        self.connection_label.setText(text+f"  ·  {connections} جلسة مصادقة  ·  {len(self.records)} صورة مؤقتة")
        for w in (self.side_device,self.device_name,self.device_management_name): w.setText(self.preferences["device_name"])
        self.session_summary.setText(f"{connections} جلسة متصلة الآن. يدعم الربط حتى أربع جلسات، وتُدار صلاحيتها معًا.")
        ready="الهاتف جاهز لاستقبال الصور." if connections and not self.paused else "الصور الجديدة متوقفة؛ استأنف الالتقاط." if self.paused else "افتح تطبيق الآيفون للاتصال." if self.server else "ابدأ الاتصال لانتظار الهاتف."
        if self.preferences["manual_send"] and connections and not self.paused: ready="إرسال يدوي؛ استخدم زر إرسال الحافظة."
        if not self.preferences["monitor_clipboard"] and connections and not self.paused: ready="المراقبة متوقفة؛ أرسل يدويًا من زر الحافظة."
        self.device_readiness.setText(ready); self.device_ready.setText(ready); self.transfer_path.connection(bool(connections))
        address=self.server.listener.getsockname()[0] if self.server else "—"
        self.network_badge.setText("LAN / TLS  ·  "+address if self.server else "LAN / TLS")
        self.device_network.setText("LAN / TLS  ·  "+address); self.device_address.setText("عنوان الكمبيوتر: "+address)
        self.connection_diagnostic.setText("عنوان الكمبيوتر: "+address+"\nجلسات مصادقة ناجحة: "+str(connections))
        self.pair_state.setText("✓ الهاتف متصل؛ يمكنك إخفاء الرمز." if connections else "الخادم جاهز؛ افتح تطبيق الآيفون وامسح الرمز." if self.server else "بانتظار بدء الاتصال.")
        self.pair_state_icon.name="check" if connections else "clock" if self.server or self.start_pending else "qr"; self.pair_state_icon.update()
        self.pair_state_description.setText("الربط يعمل. أخفِ QR للحفاظ على خصوصية الرمز." if connections else "الخادم ينتظر الهاتف. افتح التطبيق على الآيفون وامسح الرمز." if self.server else "اختر عنوان الكمبيوتر، ثم ابدأ الاتصال.")
        self.pair_start_button.setEnabled(not self.start_pending)
        self.pair_start_button.setText("جاري بدء الاتصال…" if self.start_pending else "إظهار رمز الربط" if self.server else "بدء الاتصال وعرض الرمز")
        failed=not self.server and not self.start_pending and ("تعذّر" in self.host_error.text() or "غير صالح" in self.host_error.text())
        self.pair_state_icon.color="danger" if failed else "accent"
        if failed:
            self.pair_state.setText("تعذّر بدء الاتصال"); self.pair_state_description.setText(self.host_error.text()); self.pair_state_icon.name="help"
        elif self.start_pending:
            self.pair_state.setText("جاري بدء الاتصال…"); self.pair_state_description.setText("انتظر لحظة؛ تُجهّز الخدمة في الخلفية.")
        self.pair_state_icon.update()
        self.capture_count.setText(str(self.session_captures)); self.delivery_count.setText(str(self.session_deliveries))
        self.last_delivery.setText("آخر وصول: "+(self.last_success or "—"))
        self.start_button.setText("جاري البدء…" if self.start_pending else "إيقاف الاتصال" if self.server else "بدء الاتصال")
        self.start_button.setEnabled(not self.start_pending); self.reconnect_button.setEnabled(not self.start_pending and not self.preview_mode)
        self.pause_button.setText("استئناف الالتقاط" if self.paused else "إيقاف الالتقاط")
        self.pause_button.setEnabled(self.server is not None and not self.start_pending)
        self.manual_button.setEnabled(self.server is not None and not self.paused and not self.start_pending)
        self.tray.setToolTip("MrALW Clip · "+text); self.tray_state.setText(self.preferences["device_name"]+" · "+text)
        mode = ("الاتصال متوقف" if not self.server else "متوقف مؤقتًا" if self.paused
                else "يدوي" if self.preferences["manual_send"] or not self.preferences["monitor_clipboard"]
                else "تلقائي")
        self.tray_auto.setText("وضع النقل: " + mode)
        self.tray_last.setText("آخر وصول: "+(self.last_success or "—")); self.tray_pause.setText("استئناف الالتقاط" if self.paused else "إيقاف الالتقاط مؤقتًا")
        self.tray_pause.setEnabled(self.server is not None)


def QApplication_instance():
    from PySide6.QtWidgets import QApplication
    return QApplication.instance()
