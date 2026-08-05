/**
 * PhoneFarm Dashboard — Ana JavaScript
 * Canlı izleme, cihaz yönetimi, toplu işlemler
 */
(function () {
    'use strict';

    // ─── State ────────────────────────────────────────────────
    const API = '/api';
    let devices = [];
    let selectedSerial = null;
    let monitoring = false;
    let ws = null;

    // ─── DOM Refs ─────────────────────────────────────────────
    const $ = (s) => document.querySelector(s);
    const $$ = (s) => document.querySelectorAll(s);

    const el = {
        connectionStatus: $('#connectionStatus'),
        deviceCount: $('#deviceCount'),
        onlineCount: $('#onlineCount'),
        clock: $('#clock'),
        deviceList: $('#deviceList'),
        detailPanel: $('#detailPanel'),
        taskLog: $('#taskLog'),
        apkList: $('#apkList'),
        monitorBtn: $('#monitorBtn'),
        batchAction: $('#batchAction'),
        batchShellCmd: $('#batchShellCmd'),
    };

    // ─── Clock ────────────────────────────────────────────────
    function updateClock() {
        el.clock.textContent = new Date().toLocaleTimeString('tr-TR');
    }
    setInterval(updateClock, 1000);
    updateClock();

    // ─── Toast ────────────────────────────────────────────────
    function toast(msg, type = 'info') {
        const container = $('#toastContainer');
        const div = document.createElement('div');
        div.className = `toast ${type}`;
        div.textContent = msg;
        container.appendChild(div);
        setTimeout(() => div.remove(), 3000);
    }

    // ─── API Helper ───────────────────────────────────────────
    async function api(path, options = {}) {
        const url = API + path;
        const config = {
            headers: { 'Content-Type': 'application/json' },
            ...options,
        };
        if (config.body && typeof config.body === 'object') {
            config.body = JSON.stringify(config.body);
        }
        try {
            const res = await fetch(url, config);
            if (!res.ok) throw new Error(`${res.status} ${res.statusText}`);
            return await res.json();
        } catch (e) {
            toast('❌ ' + e.message, 'error');
            throw e;
        }
    }

    // ─── Device List ──────────────────────────────────────────
    async function refreshDevices() {
        try {
            const data = await api('/devices?refresh=true');
            devices = data.devices || [];
            renderDeviceList();
            updateStatusBar();
        } catch (e) {
            // hata toast'ta gösterildi
        }
    }

    function renderDeviceList() {
        if (devices.length === 0) {
            el.deviceList.innerHTML = '<div class="empty-state">📭 Bağlı cihaz yok<br><small>USB ile telefon bağlayın veya TCP/IP ekleyin</small></div>';
            return;
        }

        el.deviceList.innerHTML = devices.map(d => {
            const online = d.online !== false;
            const battery = d.battery_level || 0;
            const battClass = battery > 60 ? 'battery-high' : battery > 30 ? 'battery-mid' : 'battery-low';
            const selected = d.serial === selectedSerial ? 'selected' : '';
            return `
                <div class="device-card ${selected}" onclick="selectDevice('${d.serial}')" data-serial="${d.serial}">
                    <div class="serial">
                        <span class="online-dot ${online ? 'online' : 'offline'}"></span>
                        ${d.serial.substring(0, 16)}...
                    </div>
                    <div class="model">${d.model || 'Bilinmeyen'}</div>
                    <div class="meta">
                        <span>🤖 ${d.android_version || '?'}</span>
                        <span class="battery">
                            🔋 %${battery}
                            <span class="battery-bar">
                                <span class="battery-fill ${battClass}" style="width:${battery}%"></span>
                            </span>
                        </span>
                    </div>
                </div>
            `;
        }).join('');
    }

    function updateStatusBar() {
        const online = devices.filter(d => d.online !== false).length;
        el.deviceCount.textContent = `📱 ${devices.length} cihaz`;
        el.onlineCount.textContent = `🟢 ${online} online`;
        el.connectionStatus.innerHTML = '<span style="color:#3fb950">🟢 Bağlı</span>';
    }

    // ─── Device Selection ─────────────────────────────────────
    window.selectDevice = async function (serial) {
        selectedSerial = serial;
        renderDeviceList();

        try {
            const data = await api(`/devices/${serial}`);
            const d = data.device || {};
            const online = d.online !== false;
            const battery = d.battery_level || 0;

            el.detailPanel.innerHTML = `
                <div class="detail-header">
                    <h2>${d.model || 'Bilinmeyen Cihaz'}</h2>
                    <span style="color:${online ? 'var(--online)' : 'var(--offline)'}">${online ? '🟢 Online' : '🔴 Offline'}</span>
                </div>

                <div class="detail-grid">
                    <div class="detail-item"><div class="label">Seri No</div><div class="value" style="font-family:monospace;font-size:11px">${d.serial || serial}</div></div>
                    <div class="detail-item"><div class="label">Model</div><div class="value">${d.model || '?'}</div></div>
                    <div class="detail-item"><div class="label">Üretici</div><div class="value">${d.manufacturer || '?'}</div></div>
                    <div class="detail-item"><div class="label">Marka</div><div class="value">${d.brand || '?'}</div></div>
                    <div class="detail-item"><div class="label">Android</div><div class="value">${d.android_version || '?'}</div></div>
                    <div class="detail-item"><div class="label">SDK</div><div class="value">${d.sdk || '?'}</div></div>
                    <div class="detail-item"><div class="label">Batarya</div><div class="value">%${battery} ${d.battery_status || ''}</div></div>
                    <div class="detail-item"><div class="label">Sıcaklık</div><div class="value">${d.battery_temp || '?'}</div></div>
                    <div class="detail-item"><div class="label">RAM</div><div class="value">${d.total_ram || '?'}</div></div>
                    <div class="detail-item"><div class="label">Depolama</div><div class="value">${d.storage_free || '?'} / ${d.storage_total || '?'}</div></div>
                    <div class="detail-item"><div class="label">Ekran</div><div class="value">${d.screen_size || '?'}</div></div>
                    <div class="detail-item"><div class="label">IP</div><div class="value" style="font-family:monospace;font-size:12px">${d.ip || 'USB'}</div></div>
                </div>

                <div class="detail-actions">
                    <button onclick="deviceAction('${serial}','screenshot')" class="btn">📸 Ekran Görüntüsü</button>
                    <button onclick="deviceAction('${serial}','record')" class="btn">🎥 10sn Kayıt</button>
                    <button onclick="deviceAction('${serial}','scrcpy')" class="btn">🖥️ scrcpy Aç</button>
                    <button onclick="deviceAction('${serial}','reboot')" class="btn btn-danger" ${!online ? 'disabled' : ''}>🔄 Yeniden Başlat</button>
                    <button onclick="deviceAction('${serial}','youtube')" class="btn">▶ YouTube</button>
                    <button onclick="deviceAction('${serial}','instagram')" class="btn">📷 Instagram</button>
                    <button onclick="deviceAction('${serial}','home')" class="btn">🏠 Home</button>
                    <button onclick="deviceAction('${serial}','back')" class="btn">⬅️ Back</button>
                    <button onclick="deviceAction('${serial}','refresh')" class="btn">🔄 Detaylı Tara</button>
                </div>

                <div style="margin-top:12px;">
                    <h4 style="font-size:13px;color:var(--text-dim)">🔧 Shell Komutu</h4>
                    <div style="display:flex;gap:8px;margin-top:6px">
                        <input type="text" id="shellCmdInput" class="input" placeholder="Komut yaz..." style="flex:1">
                        <button onclick="runShell('${serial}')" class="btn btn-primary">▶ Çalıştır</button>
                    </div>
                    <div id="shellOutput" class="terminal-output" style="margin-top:8px;display:none"></div>
                </div>
            `;
        } catch (e) {
            el.detailPanel.innerHTML = '<div class="empty-state">❌ Cihaz detayı alınamadı</div>';
        }
    };

    // ─── Device Actions ───────────────────────────────────────
    window.deviceAction = async function (serial, action) {
        switch (action) {
            case 'screenshot':
                toast('📸 Ekran görüntüsü alınıyor...');
                await api('/screenshot', {
                    method: 'POST',
                    body: { serial }
                }).then(r => {
                    if (r.success) toast('✅ Kaydedildi: ' + r.filename, 'success');
                    else toast('❌ Başarısız', 'error');
                });
                break;

            case 'record':
                toast('🎥 10 saniye kayıt başladı...');
                await api('/record', {
                    method: 'POST',
                    body: { serial, duration: 10 }
                })
                    .then(r => {
                        if (r.success) toast('✅ Kayıt bitti: ' + r.filename, 'success');
                        else toast('❌ Kayıt başarısız', 'error');
                    });
                break;

            case 'scrcpy':
                await api('/system/scrcpy', {
                    method: 'POST',
                    body: { serial, max_size: 1024 }
                }).then(r => toast(r.message || 'scrcpy başlatıldı', 'info'));
                break;

            case 'reboot':
                if (!confirm(`${serial} yeniden başlatılsın mı?`)) return;
                await api('/system/reboot', {
                    method: 'POST',
                    body: { serial }
                }).then(r => toast(r.success ? '✅ Yeniden başlatılıyor...' : '❌ Hata', r.success ? 'success' : 'error'));
                break;

            case 'youtube':
            case 'instagram':
            case 'whatsapp':
                await api(`/app/quick/${action}`, {
                    method: 'POST',
                    body: { serial }
                })
                    .then(r => toast(`✅ ${action} açıldı`, 'success'));
                break;

            case 'home':
                await api('/command/key', {
                    method: 'POST',
                    body: { serial, keycode: 3 }
                });
                break;

            case 'back':
                await api('/command/key', {
                    method: 'POST',
                    body: { serial, keycode: 4 }
                });
                break;

            case 'refresh':
                await api(`/devices/${serial}/refresh`, { method: 'POST' })
                    .then(() => selectDevice(serial));
                break;
        }
        refreshTaskLog();
    };

    // ─── Shell Command ────────────────────────────────────────
    window.runShell = async function (serial) {
        const input = $('#shellCmdInput');
        const output = $('#shellOutput');
        const cmd = input.value.trim();
        if (!cmd) return;

        try {
            const result = await api('/command/shell', {
                method: 'POST',
                body: { serial, command: cmd }
            });
            output.style.display = 'block';
            output.textContent = result.output || '(boş çıktı)';
        } catch (e) {
            output.style.display = 'block';
            output.textContent = 'Hata: ' + e.message;
        }
    };

    // ─── Batch Operations ─────────────────────────────────────
    window.runBatch = async function () {
        const action = el.batchAction.value;
        if (!action) {
            toast('⚠️ Bir işlem seçin', 'error');
            return;
        }

        const onlineSerials = devices
            .filter(d => d.online !== false)
            .map(d => d.serial);

        if (onlineSerials.length === 0) {
            toast('⚠️ Online cihaz yok', 'error');
            return;
        }

        toast(`⚡ ${onlineSerials.length} cihazda "${action}" çalıştırılıyor...`);

        try {
            switch (action) {
                case 'youtube':
                case 'instagram':
                case 'whatsapp':
                    await api('/app/start-batch', {
                        method: 'POST',
                        body: { package: `com.${action}.android`, serials: onlineSerials }
                    });
                    break;
                case 'reboot':
                    await api('/system/reboot-batch', {
                        method: 'POST',
                        body: { serials: onlineSerials }
                    });
                    break;
                case 'screenshot':
                    await api('/screenshot-batch', {
                        method: 'POST',
                        body: { serials: onlineSerials }
                    });
                    break;
                case 'shell':
                    const cmd = $('#batchShellCmd').value.trim();
                    if (!cmd) { toast('⚠️ Komut girin', 'error'); return; }
                    await api('/command/shell-batch', {
                        method: 'POST',
                        body: { command: cmd, serials: onlineSerials }
                    });
                    break;
            }
            toast('✅ Toplu işlem tamamlandı', 'success');
        } catch (e) {
            toast('❌ Toplu işlem hatası: ' + e.message, 'error');
        }
        refreshTaskLog();
    };

    // Batch action change handler
    el.batchAction.addEventListener('change', () => {
        el.batchShellCmd.style.display = el.batchAction.value === 'shell' ? 'block' : 'none';
    });

    // ─── Quick Actions ────────────────────────────────────────
    window.quickAction = async function (action) {
        if (!selectedSerial) {
            toast('⚠️ Önce bir cihaz seçin', 'error');
            return;
        }
        await deviceAction(selectedSerial, action);
    };

    // ─── APK Management ───────────────────────────────────────
    window.uploadAPK = async function () {
        const fileInput = $('#apkFile');
        const file = fileInput.files[0];
        if (!file) {
            toast('⚠️ APK dosyası seçin', 'error');
            return;
        }

        const formData = new FormData();
        formData.append('file', file);

        try {
            const res = await fetch(API + '/upload-apk', { method: 'POST', body: formData });
            const data = await res.json();
            if (data.success) {
                toast('✅ APK yüklendi: ' + data.filename, 'success');
                fileInput.value = '';
                loadAPKList();
            }
        } catch (e) {
            toast('❌ Yükleme hatası: ' + e.message, 'error');
        }
    };

    async function loadAPKList() {
        try {
            const data = await api('/apk-list');
            const apks = data.apks || [];
            if (apks.length === 0) {
                el.apkList.innerHTML = '<div style="font-size:12px;color:var(--text-dim)">Henüz APK yok</div>';
                return;
            }
            el.apkList.innerHTML = apks.map(a => `
                <div class="apk-item">
                    <span class="name" title="${a.filename}">${a.filename}</span>
                    <div style="display:flex;gap:4px">
                        <button class="btn btn-sm" onclick="installAPKToAll('${a.path.replace(/\\/g, '/')}')">📲 Kur</button>
                        <button class="btn btn-sm btn-danger" onclick="deleteAPK('${a.filename}')">🗑️</button>
                    </div>
                </div>
            `).join('');
        } catch (e) { /* ignore */ }
    }

    window.installAPKToAll = async function (apkPath) {
        const onlineSerials = devices.filter(d => d.online !== false).map(d => d.serial);
        if (onlineSerials.length === 0) {
            toast('⚠️ Online cihaz yok', 'error');
            return;
        }
        toast(`📲 ${onlineSerials.length} cihaza APK kuruluyor...`);
        try {
            await api('/apk/install-batch', {
                method: 'POST',
                body: { apk_path: apkPath, serials: onlineSerials }
            });
            toast('✅ Toplu kurulum tamamlandı', 'success');
        } catch (e) {
            toast('❌ Kurulum hatası', 'error');
        }
        refreshTaskLog();
    };

    // ─── APK Delete ──────────────────────────────────────────
    async function deleteAPK(filename) {
        if (!confirm(`"${filename}" silinsin mi?`)) return;
        try {
            const r = await fetch(API + '/apk/' + encodeURIComponent(filename), { method: 'DELETE' });
            if (!r.ok) {
                const text = await r.text();
                toast(`❌ Silme hatası (${r.status}): ${text}`, 'error');
                console.error('APK delete error:', r.status, text);
                return;
            }
            const data = await r.json();
            if (data.success) {
                toast('🗑️ APK silindi: ' + filename, 'success');
                loadAPKList();
            } else {
                toast('❌ ' + (data.error || 'Bilinmeyen hata'), 'error');
            }
        } catch (e) {
            toast('❌ ' + e.message, 'error');
        }
    }

    // ─── Task Log ─────────────────────────────────────────────
    async function refreshTaskLog() {
        try {
            const data = await api('/logs/tasks?limit=20');
            const tasks = data.tasks || [];
            if (tasks.length === 0) {
                el.taskLog.innerHTML = '<div class="empty-state">Henüz işlem yok</div>';
                return;
            }
            el.taskLog.innerHTML = tasks.slice(0, 10).map(t => {
                const time = new Date(t.timestamp).toLocaleTimeString('tr-TR');
                const statusClass = t.status === 'success' ? 'success' : 'failed';
                const icon = t.status === 'success' ? '✅' : '❌';
                return `
                    <div class="task-item ${statusClass}">
                        <span class="time">${time}</span>
                        <span class="status">${icon}</span>
                        <span>${t.action}</span>
                        <span style="font-family:monospace;font-size:10px;color:var(--text-dim)">${(t.serial || '').substring(0, 8)}</span>
                    </div>
                `;
            }).join('');
        } catch (e) { /* ignore */ }
    }

    // ─── Monitoring ───────────────────────────────────────────
    window.toggleMonitoring = function () {
        if (monitoring) {
            stopMonitoring();
        } else {
            startMonitoring();
        }
    };

    async function startMonitoring() {
        monitoring = true;
        el.monitorBtn.textContent = '⏸️ Dur';
        el.monitorBtn.classList.add('btn-primary');
        connectWebSocket();
        toast('🔄 Canlı izleme başladı', 'info');
    }

    async function stopMonitoring() {
        monitoring = false;
        el.monitorBtn.textContent = '▶️ İzle';
        el.monitorBtn.classList.remove('btn-primary');
        if (ws) { ws.close(); ws = null; }
        toast('⏸️ Canlı izleme durdu', 'info');
    }

    function connectWebSocket() {
        if (!monitoring) return;

        const protocol = location.protocol === 'https:' ? 'wss:' : 'ws:';
        const wsUrl = `${protocol}//${location.host}/ws`;

        ws = new WebSocket(wsUrl);

        ws.onopen = () => {
            el.connectionStatus.innerHTML = '<span style="color:#3fb950">🟢 Canlı</span>';
            ws.send('refresh');
        };

        ws.onmessage = (event) => {
            try {
                const msg = JSON.parse(event.data);
                if (msg.type === 'update' && msg.data) {
                    // Update device list with summary data
                    if (msg.data.devices) {
                        devices = msg.data.devices.map(d => ({
                            serial: d.serial,
                            model: d.model,
                            battery_level: d.battery,
                            android_version: d.android,
                            online: d.online,
                            screen_size: d.screen,
                        }));
                        renderDeviceList();
                        updateStatusBar();
                    }
                }
            } catch (e) { /* ignore */ }
        };

        ws.onclose = () => {
            if (monitoring) {
                el.connectionStatus.innerHTML = '<span style="color:#d2991d">🟡 Bağlantı koptu, tekrar deneniyor...</span>';
                setTimeout(connectWebSocket, 3000);
            } else {
                el.connectionStatus.innerHTML = '<span style="color:#6e7681">⚫ İzleme kapalı</span>';
            }
        };

        ws.onerror = () => {
            el.connectionStatus.innerHTML = '<span style="color:#f85149">🔴 Bağlantı hatası</span>';
        };
    }

    // ─── Init ─────────────────────────────────────────────────
    async function init() {
        try {
            // Check API health
            const status = await api('/status');
            el.connectionStatus.innerHTML = '<span style="color:#3fb950">🟢 Bağlı</span>';

            // Load initial data
            await refreshDevices();
            await loadAPKList();
            await refreshTaskLog();
            await populateApkSelect();
            await loadSchedulerTasks();
            await loadEarnings();
            await loadStats();
            await loadHealthAlerts();
            await loadGroups();
            await loadAccounts();
            await loadProxies();
            await loadSettingsValues();

            // Auto-select first online device
            const firstOnline = devices.find(d => d.online !== false);
            if (firstOnline) {
                selectDevice(firstOnline.serial);
            }

            // Start monitoring by default
            setTimeout(startMonitoring, 1000);
        } catch (e) {
            el.connectionStatus.innerHTML = '<span style="color:#f85149">🔴 Sunucuya bağlanılamadı</span>';
            setTimeout(init, 3000);
        }
    }

    // ─── Ayna Modu ────────────────────────────────────────────
    let mirrorActive = false;

    window.toggleMirror = async function () {
        if (mirrorActive) {
            await api('/mirror/stop', { method: 'POST' });
            mirrorActive = false;
            $('#mirrorToggleBtn').textContent = '🔴 Başlat';
            $('#mirrorToggleBtn').classList.remove('btn-danger');
            $('#mirrorBadge').textContent = 'KAPALI';
            $('#mirrorBadge').className = 'badge-off';
            $('#mirrorActions').style.display = 'none';
            toast('🪞 Ayna modu durduruldu', 'info');
        } else {
            const r = await api('/mirror/start', { method: 'POST', body: {} });
            if (r.success) {
                mirrorActive = true;
                $('#mirrorToggleBtn').textContent = '🟢 Durdur';
                $('#mirrorToggleBtn').classList.add('btn-danger');
                $('#mirrorBadge').textContent = `AKTİF (${r.slave_count} slave)`;
                $('#mirrorBadge').className = 'badge-on';
                $('#mirrorActions').style.display = 'grid';
                $('#mirrorInfo').textContent = `Master: ${r.master.substring(0,12)}...`;
                toast(r.message, 'success');
            } else {
                toast('⚠️ ' + (r.error || 'Başlatılamadı'), 'info');
            }
        }
    };

    window.mirrorAction = async function (action) {
        if (!mirrorActive) return toast('⚠️ Ayna modu aktif değil', 'error');
        switch (action) {
            case 'tap-center':
                await api('/mirror/tap', { method: 'POST', body: { x: 540, y: 960 } });
                break;
            case 'swipe-up':
                await api('/mirror/swipe', { method: 'POST', body: { x1: 540, y1: 1400, x2: 540, y2: 400, duration: 300 } });
                break;
            case 'swipe-down':
                await api('/mirror/swipe', { method: 'POST', body: { x1: 540, y1: 400, x2: 540, y2: 1400, duration: 300 } });
                break;
            case 'home':
                await api('/mirror/key', { method: 'POST', body: { keycode: 3 } });
                break;
            case 'back':
                await api('/mirror/key', { method: 'POST', body: { keycode: 4 } });
                break;
            case 'enter':
                await api('/mirror/key', { method: 'POST', body: { keycode: 66 } });
                break;
        }
    };

    // ─── YouTube Çiftliği ─────────────────────────────────────
    window.ytEngage = async function () {
        const query = $('#ytQuery').value.trim();
        if (!query) return toast('⚠️ Arama terimi girin', 'error');

        const watch = parseInt($('#ytWatch').value) || 45;
        const like = $('#ytLike').checked;
        const comment = $('#ytComment').value.trim() || null;

        const online = devices.filter(d => d.online !== false);
        if (online.length === 0) return toast('⚠️ Online cihaz yok', 'error');

        $('#ytStatus').textContent = `⏳ ${online.length} cihazda "${query}" işleniyor...`;
        toast(`🎬 ${online.length} cihazda YouTube etkileşimi başladı`, 'info');

        try {
            const r = await api('/yt/engage', {
                method: 'POST',
                body: { query, watch, like, comment }
            });
            $('#ytStatus').textContent = `✅ ${r.summary || 'Tamamlandı'}`;
            toast('✅ YouTube etkileşimi tamamlandı', 'success');
        } catch (e) {
            $('#ytStatus').textContent = '❌ Hata';
            toast('❌ ' + e.message, 'error');
        }
        refreshTaskLog();
    };

    // ─── Çoklu APK Girişi ─────────────────────────────────────

    function addApkRow() {
        const container = $('#tsApkList');
        const idx = container.children.length;
        const div = document.createElement('div');
        div.className = 'apk-item';
        div.dataset.idx = idx;
        div.innerHTML = `
            <div style="flex:1;display:flex;flex-direction:column;gap:4px">
                <input type="text" class="input ts-apk-pkg" placeholder="Paket adı (com.example.app)" style="font-size:11px;padding:4px 8px">
                <input type="text" class="input ts-apk-name" placeholder="Uygulama adı" style="font-size:11px;padding:4px 8px">
                <input type="text" class="input ts-apk-url" placeholder="Play Store test linki (opsiyonel)" style="font-size:11px;padding:4px 8px">
            </div>
            <button class="btn btn-sm btn-danger" onclick="removeApkRow(this)" style="margin-left:4px">✕</button>
        `;
        container.appendChild(div);
    }

    window.removeApkRow = function (btn) {
        const row = btn.closest('.apk-item');
        if ($('#tsApkList').children.length <= 1) {
            return toast('⚠️ En az bir APK gerekli', 'error');
        }
        row.remove();
    };
    window.addApkRow = addApkRow;

    function getTestApks() {
        const rows = $$('#tsApkList .apk-item');
        const apks = [];
        rows.forEach(row => {
            const pkg = row.querySelector('.ts-apk-pkg').value.trim();
            if (!pkg) return;
            apks.push({
                app_package: pkg,
                app_name: row.querySelector('.ts-apk-name').value.trim(),
                invite_url: row.querySelector('.ts-apk-url').value.trim(),
            });
        });
        return apks;
    }

    // ─── Test Seans Yönetimi ──────────────────────────────────

    window.createTestSession = async function () {
        const customer = $('#tsCustomer').value.trim();
        const test_apks = getTestApks();
        const phone_count = parseInt($('#tsPhoneCount').value) || 1;

        if (!customer) {
            return toast('⚠️ Müşteri adı girin', 'error');
        }
        if (test_apks.length === 0) {
            return toast('⚠️ En az bir APK girin', 'error');
        }

        $('#tsStatus').textContent = `⏳ Seans oluşturuluyor (${test_apks.length} APK, ${phone_count} cihaz)...`;
        toast(`🧪 Test seansı oluşturuluyor...`, 'info');

        try {
            const r = await api('/sessions/create', {
                method: 'POST',
                body: {
                    customer,
                    test_apks,
                    phone_count,
                    duration_minutes: 30
                }
            });

            if (r.success) {
                $('#tsStatus').textContent = `✅ Seans: ${r.session.session_id}`;
                toast(`✅ ${phone_count} cihaz tahsis edildi`, 'success');

                const hasInvite = test_apks.some(a => a.invite_url);
                if (hasInvite) {
                    await api(`/sessions/${r.session.session_id}/start`, { method: 'POST' });
                    toast('📲 Uygulamalar kuruluyor...', 'info');
                }
            } else {
                $('#tsStatus').textContent = `❌ ${r.error}`;
                toast('❌ ' + r.error, 'error');
            }
        } catch (e) {
            $('#tsStatus').textContent = '❌ Hata';
            toast('❌ ' + e.message, 'error');
        }
        loadSessions();
        loadCustomerSummary();
    };

    // ─── APK Action Helpers ───────────────────────────────────

    function paymentBadge(status, amount) {
        if (status === 'paid') return `<span style="color:var(--success)">✅ Ödendi${amount ? ' ('+amount+' TL)' : ''}</span>`;
        if (status === 'cancelled') return `<span style="color:var(--danger)">❌ İptal</span>`;
        return `<span style="color:var(--warning)">⏳ Ödeme Bekliyor</span>`;
    }

    function testStatusBadge(status) {
        const icons = { pending: '⏳', running: '🟢', completed: '✅', failed: '❌' };
        return `<span>${icons[status] || '⏳'} ${status}</span>`;
    }

    // ─── Session List ─────────────────────────────────────────

    window.loadSessions = async function () {
        try {
            const filter = $('#sessionFilter').value;
            const statusParam = filter ? `?status=${filter}` : '';
            const data = await api('/sessions' + statusParam);
            const sessions = data.sessions || [];
            if (sessions.length === 0) {
                $('#sessionList').innerHTML = '<div class="empty-state">Seans yok</div>';
                return;
            }
            $('#sessionList').innerHTML = sessions.slice(0, 20).map(s => {
                const icon = s.status === 'running' ? '🟢' : s.status === 'completed' ? '✅' : s.status === 'cancelled' ? '❌' : '⏳';
                const apkCount = (s.test_apks || []).length;
                const apkBrief = (s.test_apks || []).slice(0, 2).map(a =>
                    `<span style="font-size:10px;display:block">${a.app_name || a.app_package} ${paymentBadge(a.payment_status, a.paid_amount)}</span>`
                ).join('');
                const extra = (s.test_apks || []).length > 2 ? `<span style="font-size:10px;color:var(--text-dim)">+${apkCount - 2} daha</span>` : '';

                const btns = s.status === 'created'
                    ? `<div style="display:flex;gap:4px;margin-top:4px;flex-wrap:wrap">
                         <button onclick="startSession('${s.session_id}')" class="btn btn-sm">▶ Başlat</button>
                         <button onclick="cancelSession('${s.session_id}')" class="btn btn-sm btn-danger">❌</button>
                       </div>`
                    : s.status === 'running'
                    ? `<div style="display:flex;gap:4px;margin-top:4px;flex-wrap:wrap">
                         <button onclick="completeSession('${s.session_id}')" class="btn btn-sm btn-primary">✅ Tamamla</button>
                         <button onclick="cancelSession('${s.session_id}')" class="btn btn-sm btn-danger">❌</button>
                       </div>`
                    : s.status === 'completed'
                    ? `<div style="display:flex;gap:4px;margin-top:4px;flex-wrap:wrap">
                         <button onclick="showSessionDetail('${s.session_id}')" class="btn btn-sm">📋 Detay</button>
                       </div>`
                    : '';

                // Her APK için satır içi kontroller
                const apkRows = (s.test_apks || []).map(a => `
                    <div style="display:flex;align-items:center;gap:4px;margin-top:2px;padding:2px 4px;background:var(--bg);border-radius:4px;font-size:10px">
                        <span style="flex:1;overflow:hidden;text-overflow:ellipsis;white-space:nowrap" title="${a.app_package}">${a.app_name || a.app_package}</span>
                        ${a.archived ? '<span style="color:var(--text-dim)">📦</span>' : ''}
                        ${a.report_sent ? '<span style="color:var(--success)">✉️</span>' : ''}
                        <span class="${a.payment_status === 'paid' ? 'success' : a.payment_status === 'cancelled' ? 'failed' : ''}" style="font-size:9px">${paymentBadge(a.payment_status, a.paid_amount)}</span>
                        ${s.status === 'completed' ? `
                            <button onclick="updatePayment('${s.session_id}','${a.apk_id}')" class="btn btn-sm" style="padding:2px 6px;font-size:9px">💰</button>
                            ${!a.archived ? `<button onclick="archiveApk('${s.session_id}','${a.apk_id}')" class="btn btn-sm" style="padding:2px 6px;font-size:9px">📦</button>` : ''}
                            ${!a.report_sent ? `<button onclick="markReportSent('${s.session_id}','${a.apk_id}')" class="btn btn-sm" style="padding:2px 6px;font-size:9px">✉️</button>` : ''}
                        ` : ''}
                    </div>
                `).join('');

                return `
                    <div class="task-item" style="flex-direction:column;align-items:stretch">
                        <div style="display:flex;align-items:center;gap:8px">
                            <span>${icon}</span>
                            <div style="flex:1;font-size:11px">
                                <strong>${s.customer}</strong>
                                <span style="color:var(--text-dim)"> · ${apkCount} APK · ${s.assigned_phones.length} cihaz</span>
                            </div>
                            <span style="font-size:10px;color:var(--text-dim)">${s.status}</span>
                        </div>
                        <div style="margin-top:4px">${apkBrief}${extra}</div>
                        <div style="margin-top:2px">${apkRows}</div>
                        ${btns}
                    </div>
                `;
            }).join('');
        } catch (e) { /* ignore */ }
    };

    // ─── Session Actions ──────────────────────────────────────

    window.startSession = async function (sid) {
        try {
            await api(`/sessions/${sid}/start`, { method: 'POST' });
            toast('✅ Test başlatıldı', 'success');
            loadSessions();
        } catch (e) { toast('❌ ' + e.message, 'error'); }
    };

    window.completeSession = async function (sid) {
        if (!confirm('Seans tamamlansın ve rapor üretilsin mi?')) return;
        try {
            const r = await api(`/sessions/${sid}/complete`, { method: 'POST', body: { notes: '' } });
            toast(`✅ Crash: ${r.session.crashes_found} · Rapor üretildi`, 'success');
            loadSessions();
            loadCustomerSummary();
        } catch (e) { toast('❌ ' + e.message, 'error'); }
    };

    window.cancelSession = async function (sid) {
        if (!confirm('Seans iptal edilsin mi?')) return;
        try {
            await api(`/sessions/${sid}/cancel`, { method: 'POST' });
            toast('❌ Seans iptal edildi', 'info');
            loadSessions();
        } catch (e) { toast('❌ ' + e.message, 'error'); }
    };

    window.showSessionDetail = async function (sid) {
        try {
            const s = await api(`/sessions/${sid}`);
            const msg = `Müşteri: ${s.customer}
APK'lar: ${(s.test_apks || []).map(a => '\\n  • ' + (a.app_name || a.app_package) + ' [' + a.test_status + '] [' + a.payment_status + ']').join('')}
Crash: ${s.crashes_found}
Durum: ${s.status}`;
            alert(msg);
        } catch (e) { toast('❌ ' + e.message, 'error'); }
    };

    // ─── APK Payment ──────────────────────────────────────────

    window.updatePayment = async function (sid, apkId) {
        const choice = await new Promise(resolve => {
            const div = document.createElement('div');
            div.style.cssText = 'position:fixed;top:0;left:0;right:0;bottom:0;background:rgba(0,0,0,0.6);display:flex;align-items:center;justify-content:center;z-index:99999';
            div.innerHTML = `
                <div style="background:var(--bg-card);border:1px solid var(--border);border-radius:8px;padding:20px;min-width:280px">
                    <h3 style="margin-bottom:12px">💰 Ödeme Durumu</h3>
                    <select id="payStatus" style="width:100%;padding:8px;margin-bottom:8px;background:var(--bg);color:var(--text);border:1px solid var(--border);border-radius:4px">
                        <option value="pending">Ödeme Bekliyor</option>
                        <option value="paid">Ödendi</option>
                        <option value="cancelled">İptal</option>
                    </select>
                    <input type="number" id="payAmount" placeholder="Tutar (TL)" style="width:100%;padding:8px;margin-bottom:12px;background:var(--bg);color:var(--text);border:1px solid var(--border);border-radius:4px">
                    <div style="display:flex;gap:8px">
                        <button id="payConfirm" class="btn btn-primary" style="flex:1">Kaydet</button>
                        <button id="payCancel" class="btn" style="flex:1">İptal</button>
                    </div>
                </div>
            `;
            document.body.appendChild(div);
            div.querySelector('#payConfirm').onclick = () => { resolve({ status: div.querySelector('#payStatus').value, amount: parseFloat(div.querySelector('#payAmount').value) || 0 }); div.remove(); };
            div.querySelector('#payCancel').onclick = () => { resolve(null); div.remove(); };
        });
        if (!choice) return;
        try {
            await api(`/sessions/${sid}/apk/${apkId}/payment`, {
                method: 'POST',
                body: { status: choice.status, amount: choice.amount }
            });
            toast('✅ Ödeme güncellendi', 'success');
            loadSessions();
            loadCustomerSummary();
        } catch (e) { toast('❌ ' + e.message, 'error'); }
    };

    // ─── Archive / Report Sent ────────────────────────────────

    window.archiveApk = async function (sid, apkId) {
        try {
            await api(`/sessions/${sid}/apk/${apkId}/archive`, { method: 'POST' });
            toast('📦 APK arşive taşındı', 'success');
            loadSessions();
        } catch (e) { toast('❌ ' + e.message, 'error'); }
    };

    window.markReportSent = async function (sid, apkId) {
        try {
            await api(`/sessions/${sid}/apk/${apkId}/report-sent`, { method: 'POST' });
            toast('✉️ Rapor gönderildi olarak işaretlendi', 'success');
            loadSessions();
        } catch (e) { toast('❌ ' + e.message, 'error'); }
    };

    // ─── Müşteri Özeti ────────────────────────────────────────

    window.loadCustomerSummary = async function () {
        try {
            const data = await api('/customers/summary');
            const customers = data.customers || [];
            if (customers.length === 0) {
                $('#customerSummary').innerHTML = '<div class="empty-state">Müşteri yok</div>';
                return;
            }
            let html = `<div style="margin-bottom:8px;padding:6px;background:var(--bg);border-radius:4px;font-size:11px">
                <strong>📊 Genel</strong>: ${data.total_customers} müşteri · ${data.total_apks_all} APK · 💰 ${data.total_revenue} TL
            </div>`;
            customers.slice(0, 15).forEach(c => {
                html += `
                    <div style="padding:6px 8px;border-bottom:1px solid var(--border);font-size:11px">
                        <div style="display:flex;justify-content:space-between">
                            <strong>${c.customer}</strong>
                            <span>💰 ${c.total_paid} TL</span>
                        </div>
                        <div style="color:var(--text-dim);margin-top:2px">
                            ${c.total_apks} APK · ✅ ${c.completed_apks} tamam · 💰 ${c.paid_apks} ödendi · ⏳ ${c.pending_payment} beklemede
                            ${c.archived_apks > 0 ? `· 📦 ${c.archived_apks} arşiv` : ''}
                            ${c.report_sent > 0 ? `· ✉️ ${c.report_sent} rapor gönderildi` : ''}
                        </div>
                    </div>
                `;
            });
            $('#customerSummary').innerHTML = html;
        } catch (e) { /* ignore */ }
    };

    // ─── Keyboard Shortcuts ───────────────────────────────────
    document.addEventListener('keydown', (e) => {
        if (e.ctrlKey && e.key === 'r') { e.preventDefault(); refreshDevices(); }
        if (e.ctrlKey && e.key === 'Enter' && selectedSerial) {
            const input = $('#shellCmdInput');
            if (input && document.activeElement === input) {
                runShell(selectedSerial);
            }
        }
    });

    // ─── Toplu YouTube / Instagram / APK ─────────────────────

    function getOnlineSerials() {
        const online = devices.filter(d => d.online !== false);
        if (online.length === 0) {
            toast('⚠️ Online cihaz yok', 'error');
            return null;
        }
        return online.map(d => d.serial);
    }

    window.runBatchYt = async function () {
        const channelUrl = $('#batchYtUrl').value.trim();
        if (!channelUrl) return toast('⚠️ Kanal URL girin', 'error');
        const serials = getOnlineSerials();
        if (!serials) return;
        const watch = parseInt($('#batchYtWatch').value) || 30;
        $('#batchStatus').textContent = `⏳ ${serials.length} cihazda kanal izleniyor...`;
        try {
            const r = await api('/batch/yt-channel', {
                method: 'POST',
                body: { channel_url: channelUrl, watch_seconds: watch, like: true, serials }
            });
            const ok = Object.values(r.results || {}).filter(x => x && x.success !== false).length;
            $('#batchStatus').textContent = `✅ ${ok}/${serials.length} cihaz tamamlandı`;
            toast(`🎬 Toplu YouTube tamamlandı (${ok}/${serials.length})`, 'success');
        } catch (e) {
            $('#batchStatus').textContent = '❌ Hata';
            toast('❌ ' + e.message, 'error');
        }
        refreshTaskLog();
    };

    window.runBatchIg = async function () {
        const profileUrl = $('#batchIgUrl').value.trim();
        if (!profileUrl) return toast('⚠️ Profil URL girin', 'error');
        const serials = getOnlineSerials();
        if (!serials) return;
        const watch = parseInt($('#batchIgWatch').value) || 20;
        $('#batchStatus').textContent = `⏳ ${serials.length} cihazda profil ziyaret ediliyor...`;
        try {
            const r = await api('/batch/ig-profile', {
                method: 'POST',
                body: { profile_url: profileUrl, watch_seconds: watch, like: true, serials }
            });
            const ok = Object.values(r.results || {}).filter(x => x && x.success !== false).length;
            $('#batchStatus').textContent = `✅ ${ok}/${serials.length} cihaz tamamlandı`;
            toast(`📸 Toplu Instagram tamamlandı (${ok}/${serials.length})`, 'success');
        } catch (e) {
            $('#batchStatus').textContent = '❌ Hata';
            toast('❌ ' + e.message, 'error');
        }
        refreshTaskLog();
    };

    async function populateApkSelect() {
        try {
            const data = await api('/apk-list');
            const apks = data.apks || [];
            const sel = $('#batchApkSelect');
            sel.innerHTML = '<option value="">-- APK Seç --</option>' + apks.map(a =>
                `<option value="${a.path.replace(/\\/g, '/')}">${a.filename}</option>`
            ).join('');
        } catch (e) { /* ignore */ }
    }

    window.runBatchApkInstall = async function () {
        const apkPath = $('#batchApkSelect').value;
        if (!apkPath) return toast('⚠️ APK seçin', 'error');
        const serials = getOnlineSerials();
        if (!serials) return;
        $('#batchStatus').textContent = `⏳ ${serials.length} cihaza APK kuruluyor...`;
        try {
            const r = await api('/batch/apk/install', {
                method: 'POST',
                body: { apk_path: apkPath, serials }
            });
            const ok = Object.values(r.results || {}).filter(x => x && x.success !== false).length;
            $('#batchStatus').textContent = `✅ ${ok}/${serials.length} cihaza kuruldu`;
            toast(`📦 Toplu kurulum tamamlandı (${ok}/${serials.length})`, 'success');
        } catch (e) {
            $('#batchStatus').textContent = '❌ Hata';
            toast('❌ ' + e.message, 'error');
        }
        refreshTaskLog();
    };

    window.runBatchApkUninstall = async function () {
        const pkg = $('#batchApkPackage').value.trim();
        if (!pkg) return toast('⚠️ Paket adı girin', 'error');
        const serials = getOnlineSerials();
        if (!serials) return;
        $('#batchStatus').textContent = `⏳ ${serials.length} cihazdan paket siliniyor...`;
        try {
            const r = await api('/batch/apk/uninstall', {
                method: 'POST',
                body: { package: pkg, serials }
            });
            const ok = Object.values(r.results || {}).filter(x => x && x.success !== false).length;
            $('#batchStatus').textContent = `✅ ${ok}/${serials.length} cihazdan silindi`;
            toast(`🗑 Toplu silme tamamlandı (${ok}/${serials.length})`, 'success');
        } catch (e) {
            $('#batchStatus').textContent = '❌ Hata';
            toast('❌ ' + e.message, 'error');
        }
        refreshTaskLog();
    };

    // ─── Otonom Görevler ─────────────────────────────────────

    $('#schedMode').addEventListener('change', function () {
        $('#schedTimes').style.display = this.value === 'daily' ? 'block' : 'none';
    });

    window.createSchedulerTask = async function () {
        const taskType = $('#schedType').value;
        const name = $('#schedName').value.trim();
        const target = $('#schedTarget').value.trim();
        const mode = $('#schedMode').value;
        const groupId = $('#schedGroup').value;
        if (!name || !target) return toast('⚠️ Görev adı ve hedef zorunlu', 'error');

        const config = { serials: null, group_id: groupId || null };
        if (taskType === 'yt_channel') {
            config.channel_url = target;
            config.watch_seconds = parseInt($('#batchYtWatch').value) || 30;
            config.like = true;
        } else if (taskType === 'ig_profile') {
            config.profile_url = target;
            config.watch_seconds = parseInt($('#batchIgWatch').value) || 20;
            config.like = true;
        } else if (taskType === 'apk_install') {
            config.apk_path = target;
        } else if (taskType === 'apk_uninstall') {
            config.package = target;
        } else if (taskType === 'wa_message') {
            const parts = target.split('|');
            config.phone_number = (parts[0] || '').trim();
            config.message = (parts[1] || '').trim();
            if (!config.message) return toast('⚠️ Hedef "numara|mesaj" formatında olmalı', 'error');
        }

        const scheduleTimes = $('#schedTimes').value
            .split(',')
            .map(t => t.trim())
            .filter(t => /^\d{2}:\d{2}$/.test(t));

        try {
            await api('/batch/tasks', {
                method: 'POST',
                body: {
                    task_type: taskType,
                    name,
                    config,
                    mode,
                    interval_minutes: parseInt($('#schedInterval').value) || 5,
                    schedule_times: scheduleTimes
                }
            });
            toast('⏰ Görev oluşturuldu', 'success');
            $('#schedName').value = '';
            $('#schedTarget').value = '';
            loadSchedulerTasks();
        } catch (e) {
            toast('❌ ' + e.message, 'error');
        }
    };

    window.loadSchedulerTasks = async function () {
        try {
            const data = await api('/batch/tasks');
            const tasks = data.tasks || [];
            const el = $('#schedList');
            if (tasks.length === 0) {
                el.innerHTML = '<div class="empty-state">Görev yok</div>';
                return;
            }
            el.innerHTML = tasks.map(t => `
                <div class="log-entry" style="display:flex;flex-direction:column;gap:4px">
                    <div style="display:flex;justify-content:space-between;align-items:center">
                        <strong>${t.enabled ? '🟢' : '⚪'} ${t.name}</strong>
                        <div style="display:flex;gap:4px">
                            <button class="btn btn-sm" onclick="toggleTask('${t.id}')">${t.enabled ? '⏸' : '▶'}</button>
                            <button class="btn btn-sm" onclick="runTaskNow('${t.id}')">⚡</button>
                            <button class="btn btn-sm btn-danger" onclick="deleteTask('${t.id}')">🗑</button>
                        </div>
                    </div>
                    <div style="font-size:10px;color:var(--text-dim)">
                        ${t.task_type} · ${t.mode === 'daily' ? (t.schedule_times || []).join(', ') : `her ${t.interval_minutes} dk`}
                        ${t.last_run ? ` · son: ${t.last_run.slice(11, 16)}` : ''}
                    </div>
                </div>
            `).join('');
        } catch (e) { /* ignore */ }
    };

    window.toggleTask = async function (id) {
        const task = (await api('/batch/tasks')).tasks.find(t => t.id === id);
        if (!task) return;
        await api(`/batch/tasks/${id}/toggle`, { method: 'POST', body: { enabled: !task.enabled } });
        loadSchedulerTasks();
    };

    window.runTaskNow = async function (id) {
        try {
            const r = await api(`/batch/tasks/${id}/run-now`, { method: 'POST' });
            toast(r.message || '⚡ Görev başlatıldı', 'success');
        } catch (e) {
            toast('❌ ' + e.message, 'error');
        }
    };

    window.deleteTask = async function (id) {
        await api(`/batch/tasks/${id}`, { method: 'DELETE' });
        toast('🗑 Görev silindi', 'success');
        loadSchedulerTasks();
    };

    // ─── Toplu WhatsApp ──────────────────────────────────────

    window.runBatchWhatsApp = async function () {
        const phone = $('#waPhone').value.trim();
        const message = $('#waMessage').value.trim();
        if (!phone || !message) return toast('⚠️ Numara ve mesaj zorunlu', 'error');
        const serials = getOnlineSerials();
        if (!serials) return;
        $('#waStatus').textContent = `⏳ ${serials.length} cihaza mesaj gönderiliyor...`;
        try {
            const r = await api('/batch/wa-message', {
                method: 'POST',
                body: { phone_number: phone, message, serials }
            });
            const ok = Object.values(r.results || {}).filter(x => x && x.success !== false).length;
            $('#waStatus').textContent = `✅ ${ok}/${serials.length} cihaza gönderildi`;
            toast(`💬 WhatsApp toplu mesaj tamamlandı (${ok}/${serials.length})`, 'success');
        } catch (e) {
            $('#waStatus').textContent = '❌ Hata';
            toast('❌ ' + e.message, 'error');
        }
    };

    // ─── Kazanç Hesaplayıcı ──────────────────────────────────

    window.loadEarnings = async function () {
        try {
            const days = parseInt($('#earnDays').value) || 30;
            const [earn, rates] = await Promise.all([
                api(`/earnings?days=${days}`),
                api('/earnings/rates')
            ]);

            const r = rates.rates || {};
            $('#earnRates').innerHTML =
                `Tarifeler: izleme ${r.watch_per_min}/dk · beğeni ${r.like} · kurulum ${r.apk_install}`;

            const byAction = (earn.by_action || []).map(a =>
                `<div>• ${a.action}: ${a.tasks} adet → <strong>${a.earnings.toFixed(2)} TL</strong></div>`
            ).join('');
            const byDevice = (earn.by_device || []).slice(0, 5).map(d =>
                `<div>• ${d.device}: <strong>${d.earnings.toFixed(2)} TL</strong></div>`
            ).join('');

            $('#earnSummary').innerHTML = `
                <div style="font-size:16px;font-weight:700;margin-bottom:6px">
                    💰 Toplam: ${earn.total_earnings.toFixed(2)} TL
                </div>
                <div style="color:var(--text-dim);margin-bottom:4px">Görev türüne göre:</div>
                ${byAction || '<div>Veri yok</div>'}
                <div style="color:var(--text-dim);margin:6px 0 4px">Cihaza göre:</div>
                ${byDevice || '<div>Veri yok</div>'}`;
        } catch (e) { /* ignore */ }
    };

    // ─── Görev İstatistikleri + Grafik ───────────────────────

    window.loadStats = async function () {
        try {
            const s = await api('/stats/tasks');
            const daily = s.daily || {};
            const days = Object.keys(daily);
            const max = Math.max(1, ...days.map(d => daily[d].total));

            let bars = '';
            for (const d of days.slice(-14)) {
                const item = daily[d];
                const h = Math.max(2, Math.round((item.total / max) * 60));
                bars += `
                    <div style="display:flex;flex-direction:column;align-items:center;flex:1">
                        <div title="${d}: ${item.total} (ok: ${item.success || 0}, fail: ${item.failed || 0})"
                             style="width:18px;height:${h}px;background:var(--primary);border-radius:3px"></div>
                        <div style="font-size:9px;color:var(--text-dim);margin-top:2px">${d.slice(5)}</div>
                    </div>`;
            }

            $('#statsChart').innerHTML =
                `<div style="display:flex;align-items:flex-end;gap:4px;height:70px">${bars || '<div style="color:var(--text-dim)">Veri yok</div>'}</div>`;

            $('#statsSummary').innerHTML =
                `Toplam: ${s.total} · Başarılı: ${s.success} · Başarı oranı: <strong>%${s.success_rate}</strong>`;
        } catch (e) { /* ignore */ }
    };

    // ─── Sağlık Uyarıları ────────────────────────────────────

    window.loadHealthAlerts = async function () {
        try {
            const data = await api('/health/alerts');
            const alerts = data.alerts || [];
            if (alerts.length === 0) {
                $('#healthAlerts').innerHTML = '<div style="color:var(--success)">✅ Son uyarı yok</div>';
                return;
            }
            $('#healthAlerts').innerHTML = alerts.slice(0, 8).map(a => `
                <div style="padding:4px 0;border-bottom:1px solid var(--border)">
                    <div style="color:var(--warning)">⚠️ ${a.serial}</div>
                    <div style="color:var(--text-dim);font-size:10px">${a.timestamp} · ${a.details.message || ''}</div>
                </div>`).join('');
        } catch (e) { /* ignore */ }
    };

    // ─── Ayarlar ─────────────────────────────────────────────

    window.saveAntiBan = async function () {
        try {
            await api('/antiban', { method: 'POST', body: {
                min_delay: parseFloat($('#abMin').value), max_delay: parseFloat($('#abMax').value)
            }});
            toast('🛡 Anti-ban ayarları kaydedildi', 'success');
        } catch (e) { toast('❌ ' + e.message, 'error'); }
    };

    window.saveHealth = async function () {
        try {
            await api('/health/settings', { method: 'POST', body: {
                temp_limit: parseFloat($('#htTemp').value), battery_low: parseInt($('#htBatt').value)
            }});
            toast('🩺 Sağlık eşikleri kaydedildi', 'success');
        } catch (e) { toast('❌ ' + e.message, 'error'); }
    };

    window.saveTelegram = async function () {
        try {
            await api('/telegram/config', { method: 'POST', body: {
                token: $('#tgToken').value.trim(), chat_id: $('#tgChat').value.trim()
            }});
            toast('🤖 Telegram kaydedildi', 'success');
        } catch (e) { toast('❌ ' + e.message, 'error'); }
    };

    window.testTelegram = async function () {
        try {
            const r = await api('/telegram/test', { method: 'POST' });
            toast(r.message || 'Test sonucu', r.success ? 'success' : 'error');
        } catch (e) { toast('❌ ' + e.message, 'error'); }
    };

    async function loadSettingsValues() {
        try {
            const [ab, h, tg] = await Promise.all([
                api('/antiban'), api('/health/settings'), api('/telegram/config')
            ]);
            $('#abMin').value = ab.antiban.min_delay;
            $('#abMax').value = ab.antiban.max_delay;
            $('#htTemp').value = h.health.temp_limit;
            $('#htBatt').value = h.health.battery_low;
            $('#tgToken').value = tg.telegram.token;
            $('#tgChat').value = tg.telegram.chat_id;
        } catch (e) { /* ignore */ }
    }

    // ─── Cihaz Grupları ──────────────────────────────────────

    window.loadGroups = async function () {
        try {
            const data = await api('/groups');
            const groups = data.groups || [];
            const listEl = $('#groupList');
            const schedEl = $('#schedGroup');

            // Scheduler selector'ı güncelle
            schedEl.innerHTML = '<option value="">🌐 Tüm Online Cihazlar</option>' +
                groups.map(g => `<option value="${g.id}">👥 ${g.name} (${(g.serials || []).length})</option>`).join('');

            if (groups.length === 0) {
                listEl.innerHTML = '<div class="empty-state">Grup yok</div>';
                return;
            }
            listEl.innerHTML = groups.map(g => `
                <div style="display:flex;justify-content:space-between;align-items:center;padding:4px 0;border-bottom:1px solid var(--border)">
                    <div><strong>${g.name}</strong><br><span style="color:var(--text-dim);font-size:10px">${(g.serials || []).join(', ') || 'boş'}</span></div>
                    <button class="btn btn-sm btn-danger" onclick="deleteGroup('${g.id}')">🗑</button>
                </div>`).join('');
        } catch (e) { /* ignore */ }
    };

    window.createGroup = async function () {
        const name = $('#groupName').value.trim();
        if (!name) return toast('⚠️ Grup adı girin', 'error');
        // Seçili online cihazları ekle
        const serials = devices.filter(d => d.online !== false).map(d => d.serial);
        try {
            await api('/groups', { method: 'POST', body: { name, serials } });
            toast('👥 Grup oluşturuldu', 'success');
            $('#groupName').value = '';
            loadGroups();
        } catch (e) { toast('❌ ' + e.message, 'error'); }
    };

    window.deleteGroup = async function (id) {
        await api(`/groups/${id}`, { method: 'DELETE' });
        toast('🗑 Grup silindi', 'success');
        loadGroups();
    };

    // ─── Çoklu Hesap ─────────────────────────────────────────

    window.loadAccounts = async function () {
        try {
            const data = await api('/accounts');
            const accounts = data.accounts || [];
            if (accounts.length === 0) {
                $('#accountList').innerHTML = '<div class="empty-state">Hesap yok</div>';
                return;
            }
            $('#accountList').innerHTML = accounts.map(a => `
                <div style="display:flex;justify-content:space-between;align-items:center;padding:4px 0;border-bottom:1px solid var(--border)">
                    <div>
                        <div>${platformIcon(a.platform)} <strong>${a.username}</strong> <span style="color:var(--text-dim)">(${a.platform})</span></div>
                        <div style="color:var(--text-dim);font-size:10px">${a.serial ? '📱 ' + a.serial : 'cihaz yok'}</div>
                    </div>
                    <button class="btn btn-sm btn-danger" onclick="deleteAccount('${a.id}')">🗑</button>
                </div>`).join('');
        } catch (e) { /* ignore */ }
    };

    window.createAccount = async function () {
        const username = $('#accUsername').value.trim();
        if (!username) return toast('⚠️ Kullanıcı adı gerekli', 'error');
        try {
            await api('/accounts', { method: 'POST', body: {
                platform: $('#accPlatform').value,
                username,
                password: $('#accPassword').value.trim(),
                serial: $('#accSerial').value.trim()
            }});
            toast('👤 Hesap eklendi', 'success');
            $('#accUsername').value = ''; $('#accPassword').value = ''; $('#accSerial').value = '';
            loadAccounts();
        } catch (e) { toast('❌ ' + e.message, 'error'); }
    };

    window.deleteAccount = async function (id) {
        await api(`/accounts/${id}`, { method: 'DELETE' });
        toast('🗑 Hesap silindi', 'success');
        loadAccounts();
    };

    function platformIcon(p) {
        const icons = { youtube: '🎬', instagram: '📸', whatsapp: '💬' };
        return icons[p] || '🌐';
    }

    // ─── Proxy Yönetimi ──────────────────────────────────────

    window.loadProxies = async function () {
        try {
            const data = await api('/proxies');
            const proxies = data.proxies || [];
            if (proxies.length === 0) {
                $('#proxyList').innerHTML = '<div class="empty-state">Proxy yok</div>';
                return;
            }
            $('#proxyList').innerHTML = proxies.map(p => `
                <div style="display:flex;justify-content:space-between;align-items:center;padding:4px 0;border-bottom:1px solid var(--border)">
                    <div>
                        <div><strong>${p.ip}:${p.port}</strong> <span style="color:var(--text-dim)">${p.protocol}</span></div>
                        <div style="color:var(--text-dim);font-size:10px">${p.assigned_serial ? '📱 ' + p.assigned_serial : 'atanmamış'}</div>
                    </div>
                    <div style="display:flex;gap:4px">
                        ${p.assigned_serial ? `<button class="btn btn-sm" onclick="applyProxy('${p.id}')">▶</button>` : ''}
                        <button class="btn btn-sm btn-danger" onclick="deleteProxy('${p.id}')">🗑</button>
                    </div>
                </div>`).join('');
        } catch (e) { /* ignore */ }
    };

    window.createProxy = async function () {
        const ip = $('#proxyIp').value.trim();
        const port = $('#proxyPort').value.trim();
        if (!ip || !port) return toast('⚠️ IP ve port gerekli', 'error');
        try {
            await api('/proxies', { method: 'POST', body: {
                ip, port: parseInt(port),
                username: $('#proxyUser').value.trim(),
                password: $('#proxyPass').value.trim(),
                assigned_serial: $('#proxySerial').value.trim()
            }});
            toast('🌐 Proxy eklendi', 'success');
            $('#proxyIp').value = ''; $('#proxyPort').value = '';
            $('#proxyUser').value = ''; $('#proxyPass').value = '';
            $('#proxySerial').value = '';
            loadProxies();
        } catch (e) { toast('❌ ' + e.message, 'error'); }
    };

    window.deleteProxy = async function (id) {
        await api(`/proxies/${id}`, { method: 'DELETE' });
        toast('🗑 Proxy silindi', 'success');
        loadProxies();
    };

    window.applyProxy = async function (id) {
        try {
            const r = await api(`/proxies/${id}/apply`, { method: 'POST' });
            toast(r.success ? '▶ Proxy uygulandı' : '⚠️ ' + (r.error || 'Hata'), r.success ? 'success' : 'error');
        } catch (e) { toast('❌ ' + e.message, 'error'); }
    };

    // Expose to global scope for HTML onclick handlers
    window.refreshDevices = refreshDevices;
    window.selectDevice = selectDevice;
    window.deviceAction = deviceAction;
    window.runShell = runShell;
    window.quickAction = quickAction;
    window.uploadAPK = uploadAPK;
    window.installAPKToAll = installAPKToAll;
    window.deleteAPK = deleteAPK;
    window.runBatch = runBatch;
    window.toggleMonitoring = toggleMonitoring;
    window.toggleMirror = toggleMirror;
    window.mirrorAction = mirrorAction;
    window.ytEngage = ytEngage;
    window.createTestSession = createTestSession;
    window.loadSessions = loadSessions;
    window.loadCustomerSummary = loadCustomerSummary;
    window.loadSchedulerTasks = loadSchedulerTasks;
    window.loadAPKList = loadAPKList;
    window.loadEarnings = loadEarnings;
    window.loadStats = loadStats;
    window.loadHealthAlerts = loadHealthAlerts;
    window.loadGroups = loadGroups;
    window.loadAccounts = loadAccounts;
    window.loadProxies = loadProxies;
    window.loadSettingsValues = loadSettingsValues;

    // Start
    init();
})();
