/* ==========================================================================
   paper-close-reading · 纯原生划线与批注引擎（路线 A 离线单文件 + 路线 B 本地同步）
   零第三方依赖，兼容 file:// 与 http://localhost
   ========================================================================== */
(function(){
  'use strict';
  if (window.__PCR_ANNOTATOR_INIT__) return;
  window.__PCR_ANNOTATOR_INIT__ = true;

  var COLORS = ['yellow', 'green', 'blue', 'pink'];
  var COLOR_LABEL = { yellow: '黄', green: '绿', blue: '蓝', pink: '粉' };

  var state = {
    paperId: '',
    paperTitle: '',
    updatedAt: 0,
    items: [],
    deletedIds: {},
    filter: 'all',     // 'all' | 'note'
    query: '',
    defaultStyle: 'bg', // 'bg' | 'ul'
    serverOnline: false,
    syncTimer: null,
    pendingRange: null,
    editingId: null,
    editingBlockTarget: null
  };

  /* ---------------- 基础工具 ---------------- */
  function uid(){
    return 'a_' + Date.now().toString(36) + '_' + Math.random().toString(36).slice(2, 7);
  }
  function escHtml(s){
    return String(s || '')
      .replace(/&/g, '&amp;').replace(/</g, '&lt;')
      .replace(/>/g, '&gt;').replace(/"/g, '&quot;');
  }
  function fmtTime(ts){
    if (!ts) return '';
    var d = new Date(ts);
    var p = function(n){ return n < 10 ? '0' + n : '' + n; };
    return d.getFullYear() + '-' + p(d.getMonth() + 1) + '-' + p(d.getDate()) + ' ' + p(d.getHours()) + ':' + p(d.getMinutes());
  }
  function getPaperMeta(){
    var m = document.querySelector('meta[name="paper-id"]');
    var pid = (m && m.getAttribute('content') || '').trim();
    if (!pid){
      var seg = (location.pathname || '').split('/').filter(Boolean);
      pid = decodeURIComponent(seg.slice(-2).join('_') || document.title || 'paper')
        .replace(/[^a-zA-Z0-9\u4e00-\u9fff_-]+/g, '-').slice(0, 80);
    }
    var title = (document.title || pid).replace(/\s*·\s*中文精读\s*$/, '').trim();
    return { paperId: pid, paperTitle: title };
  }
  function storageKey(){ return 'pcr-notes:' + state.paperId; }

  function showToast(msg){
    var t = document.getElementById('pcr-toast');
    if (!t) return;
    t.textContent = msg;
    t.classList.add('on');
    clearTimeout(t._tm);
    t._tm = setTimeout(function(){ t.classList.remove('on'); }, 2200);
  }

  /* ---------------- 语义块与文本节点工具 ---------------- */
  function ensureBlockIds(){
    var art = document.querySelector('article');
    if (!art) return;
    var sels = 'p, li, figcaption, .plain, .callout, td, q, .fcard, figure.fig, h2, h3, h4';
    var idx = 1;
    art.querySelectorAll(sels).forEach(function(el){
      if (el.closest('.pcr-ui') || el.closest('#pcr-print-notes')) return;
      if (!el.getAttribute('data-bid')){
        el.setAttribute('data-bid', 'b' + String(idx).padStart(4, '0'));
      }
      idx++;
    });
  }

  function isSkippedNode(node){
    var el = node.nodeType === 1 ? node : node.parentElement;
    if (!el) return true;
    return Boolean(
      el.closest('.katex') ||
      el.closest('.pcr-ui') ||
      el.closest('.pcr-block-btn') ||
      el.closest('#pcr-print-notes') ||
      el.closest('script, style, noscript, button, textarea, input')
    );
  }

  function getTextNodes(root){
    var list = [];
    if (!root) return list;
    var tw = document.createTreeWalker(root, NodeFilter.SHOW_TEXT, {
      acceptNode: function(n){
        if (!n.nodeValue) return NodeFilter.FILTER_REJECT;
        if (isSkippedNode(n)) return NodeFilter.FILTER_REJECT;
        return NodeFilter.FILTER_ACCEPT;
      }
    });
    var cur;
    while ((cur = tw.nextNode())) list.push(cur);
    return list;
  }

  function buildFlatMap(root){
    var nodes = getTextNodes(root);
    var parts = [], spans = [], pos = 0;
    for (var i = 0; i < nodes.length; i++){
      var txt = nodes[i].nodeValue;
      spans.push({ node: nodes[i], start: pos, end: pos + txt.length });
      parts.push(txt);
      pos += txt.length;
    }
    return { text: parts.join(''), spans: spans };
  }

  function findSectionInfo(el){
    var sec = el && el.closest ? el.closest('section[id]') : null;
    if (!sec) return { sectionId: 'top', sectionTitle: '导读 / 正文顶部' };
    var h = sec.querySelector('h2.sec-h, h2, h3');
    var title = h ? h.textContent.replace(/\s+/g, ' ').trim() : sec.id;
    return { sectionId: sec.id, sectionTitle: title };
  }

  function getBlockContainerFromRange(range){
    var art = document.querySelector('article');
    if (!art) return null;
    var anc = range.commonAncestorContainer;
    var el = anc.nodeType === 1 ? anc : anc.parentElement;
    if (!el || !art.contains(el)) return null;
    var blk = el.closest('[data-bid]');
    if (blk && art.contains(blk)) return blk;
    var sec = el.closest('section[id]');
    if (sec && art.contains(sec)) return sec;
    return art;
  }

  function rangeToAnchor(range){
    var container = getBlockContainerFromRange(range);
    if (!container) return null;
    var map = buildFlatMap(container);
    if (!map.text) return null;

    // 计算选区在 container 平铺文本中的起止偏移
    var startOff = -1, endOff = -1;
    var exactParts = [];
    for (var i = 0; i < map.spans.length; i++){
      var sp = map.spans[i];
      var n = sp.node;
      if (!range.intersectsNode(n)) continue;
      var s = 0, e = n.nodeValue.length;
      if (n === range.startContainer) s = range.startOffset;
      if (n === range.endContainer) e = range.endOffset;
      if (e <= s) continue;
      if (startOff === -1) startOff = sp.start + s;
      endOff = sp.start + e;
      exactParts.push(n.nodeValue.slice(s, e));
    }
    var exact = exactParts.join('');
    if (!exact.trim() || startOff < 0 || endOff <= startOff) return null;

    var blockId = container.getAttribute('data-bid') || container.id || '__article__';
    var sec = findSectionInfo(container);
    return {
      blockId: blockId,
      sectionId: sec.sectionId,
      sectionTitle: sec.sectionTitle,
      exact: exact,
      prefix: map.text.slice(Math.max(0, startOff - 32), startOff),
      suffix: map.text.slice(endOff, endOff + 32),
      startOffset: startOff,
      endOffset: endOff
    };
  }

  /* ---------------- 渲染与撤销高亮 ---------------- */
  function unwrapHighlight(id){
    var marks = document.querySelectorAll('mark.pcr-hl[data-pcr-id="' + id + '"]');
    var parents = new Set();
    marks.forEach(function(m){
      var p = m.parentNode;
      if (!p) return;
      while (m.firstChild) p.insertBefore(m.firstChild, m);
      p.removeChild(m);
      parents.add(p);
    });
    parents.forEach(function(p){ try { p.normalize(); } catch(e){} });
  }

  function unwrapAllHighlights(){
    var marks = [].slice.call(document.querySelectorAll('mark.pcr-hl'));
    var parents = new Set();
    for (var i = marks.length - 1; i >= 0; i--){
      var m = marks[i], p = m.parentNode;
      if (!p) continue;
      while (m.firstChild) p.insertBefore(m.firstChild, m);
      p.removeChild(m);
      parents.add(p);
    }
    parents.forEach(function(p){ try { p.normalize(); } catch(e){} });
  }

  function resolveContainer(blockId){
    if (!blockId || blockId === '__article__') return document.querySelector('article');
    return document.querySelector('[data-bid="' + blockId + '"]')
      || document.getElementById(blockId)
      || document.querySelector('article');
  }

  function locateOffsets(flat, item){
    var exact = item.exact || '';
    if (!exact) return null;
    if (typeof item.startOffset === 'number' && typeof item.endOffset === 'number'){
      if (flat.slice(item.startOffset, item.endOffset) === exact){
        return { start: item.startOffset, end: item.endOffset };
      }
    }
    // 上下文模糊匹配兜底
    var best = null, bestScore = -1, idx = 0;
    while ((idx = flat.indexOf(exact, idx)) !== -1){
      var score = 0;
      if (item.prefix){
        var pre = flat.slice(Math.max(0, idx - item.prefix.length), idx);
        for (var k = 1; k <= Math.min(pre.length, item.prefix.length); k++){
          if (pre[pre.length - k] === item.prefix[item.prefix.length - k]) score++;
          else break;
        }
      }
      if (item.suffix){
        var suf = flat.slice(idx + exact.length, idx + exact.length + item.suffix.length);
        for (var j = 0; j < Math.min(suf.length, item.suffix.length); j++){
          if (suf[j] === item.suffix[j]) score++;
          else break;
        }
      }
      if (score > bestScore){ bestScore = score; best = { start: idx, end: idx + exact.length }; }
      idx += 1;
    }
    return best;
  }

  function applyTextHighlight(item){
    var container = resolveContainer(item.blockId);
    if (!container) return false;
    var map = buildFlatMap(container);
    var loc = locateOffsets(map.text, item);
    if (!loc) return false;

    var slices = [];
    for (var i = 0; i < map.spans.length; i++){
      var sp = map.spans[i];
      var s = Math.max(loc.start, sp.start);
      var e = Math.min(loc.end, sp.end);
      if (e > s){
        slices.push({ node: sp.node, localStart: s - sp.start, localEnd: e - sp.start });
      }
    }
    if (!slices.length) return false;

    // 逆序切分包裹，避免偏移失效
    for (var k = slices.length - 1; k >= 0; k--){
      var sl = slices[k];
      var target = sl.node;
      if (sl.localEnd < target.nodeValue.length) target.splitText(sl.localEnd);
      if (sl.localStart > 0) target = target.splitText(sl.localStart);
      var mark = document.createElement('mark');
      mark.className = 'pcr-hl';
      mark.setAttribute('data-pcr-id', item.id);
      mark.setAttribute('data-color', item.color || 'yellow');
      mark.setAttribute('data-style', item.style || 'bg');
      mark.setAttribute('data-has-note', item.note && item.note.trim() ? '1' : '0');
      if (k === slices.length - 1) mark.setAttribute('data-pcr-end', '1');
      target.parentNode.insertBefore(mark, target);
      mark.appendChild(target);
    }
    return true;
  }

  function rerenderAllHighlights(){
    unwrapAllHighlights();
    state.items.forEach(function(item){
      if (item.kind === 'text') applyTextHighlight(item);
    });
    updateBlockButtons();
    renderDrawer();
    updateTopCount();
  }

  /* ---------------- 公式卡 / 图片的块级批注按钮 ---------------- */
  function getBlockLabel(el){
    if (el.classList.contains('fcard')){
      var tag = el.querySelector('.fhead .tag');
      var fn = el.querySelector('.fhead .fname');
      return ((tag ? tag.textContent.trim() : '公式') + (fn ? ' · ' + fn.textContent.trim() : '')).trim();
    }
    if (el.tagName === 'FIGURE'){
      var cap = el.querySelector('figcaption b');
      var full = el.querySelector('figcaption');
      var raw = cap ? cap.textContent.trim() : (full ? full.textContent.trim().slice(0, 48) : '论文插图');
      return raw.slice(0, 60);
    }
    return '卡片批注';
  }

  function installBlockButtons(){
    var art = document.querySelector('article');
    if (!art) return;
    art.querySelectorAll('.fcard[data-bid], figure.fig[data-bid]').forEach(function(el){
      if (el.querySelector(':scope > .pcr-block-btn')) return;
      var btn = document.createElement('button');
      btn.type = 'button';
      btn.className = 'pcr-block-btn pcr-ui';
      btn.setAttribute('data-bid-for', el.getAttribute('data-bid'));
      btn.textContent = '+ 批注';
      btn.title = '为该公式卡或图片添加/查看批注';
      btn.addEventListener('click', function(ev){
        ev.stopPropagation();
        var bid = el.getAttribute('data-bid');
        var existing = state.items.find(function(it){ return it.kind === 'block' && it.blockId === bid; });
        var rect = btn.getBoundingClientRect();
        if (existing){
          openEditorForItem(existing.id, rect);
        } else {
          openEditorForNewBlock(el, rect);
        }
      });
      el.appendChild(btn);
    });
    updateBlockButtons();
  }

  function updateBlockButtons(){
    var counts = {};
    state.items.forEach(function(it){
      if (it.kind === 'block') counts[it.blockId] = (counts[it.blockId] || 0) + 1;
    });
    document.querySelectorAll('.pcr-block-btn').forEach(function(btn){
      var bid = btn.getAttribute('data-bid-for');
      var n = counts[bid] || 0;
      if (n > 0){
        btn.textContent = '批注 · ' + n;
        btn.classList.add('has-notes');
      } else {
        btn.textContent = '+ 批注';
        btn.classList.remove('has-notes');
      }
    });
  }

  /* ---------------- 持久化：路线 A（离线）+ 路线 B（本地服务） ---------------- */
  function readEmbeddedData(){
    var s = document.getElementById('pcr-annotations');
    if (!s) return null;
    try {
      var parsed = JSON.parse(s.textContent || '[]');
      if (Array.isArray(parsed)) return { updatedAt: 0, items: parsed };
      if (parsed && Array.isArray(parsed.items)) return parsed;
    } catch(e){}
    return null;
  }

  function readLocalData(){
    try {
      var raw = localStorage.getItem(storageKey());
      if (!raw) return null;
      var parsed = JSON.parse(raw);
      if (parsed && Array.isArray(parsed.items)) return parsed;
    } catch(e){}
    return null;
  }

  function mergeDatasets(datasets){
    // 按 id 合并，同一 id 取 updatedAt 更新的一版，并用 deletedIds 防止已删条目复活
    var byId = {};
    var deleted = {};
    var maxUpd = 0;
    datasets.forEach(function(ds){
      if (!ds) return;
      if (ds.updatedAt && ds.updatedAt > maxUpd) maxUpd = ds.updatedAt;
      if (ds.deletedIds && typeof ds.deletedIds === 'object'){
        Object.keys(ds.deletedIds).forEach(function(k){
          var ts = Number(ds.deletedIds[k]) || 0;
          if (!deleted[k] || ts > deleted[k]) deleted[k] = ts;
        });
      }
      if (!Array.isArray(ds.items)) return;
      ds.items.forEach(function(it){
        if (!it || !it.id) return;
        var prev = byId[it.id];
        if (!prev || (it.updatedAt || 0) >= (prev.updatedAt || 0)){
          byId[it.id] = it;
        }
      });
    });
    var list = Object.keys(byId).filter(function(k){
      var it = byId[k];
      return !(deleted[k] && deleted[k] >= (it.updatedAt || 0));
    }).map(function(k){ return byId[k]; });
    list.sort(function(a, b){ return (a.createdAt || 0) - (b.createdAt || 0); });
    return { updatedAt: maxUpd, items: list, deletedIds: deleted };
  }

  function buildPayload(){
    return {
      version: 1,
      paperId: state.paperId,
      paperTitle: state.paperTitle,
      updatedAt: state.updatedAt,
      items: state.items,
      deletedIds: state.deletedIds
    };
  }

  function writeEmbeddedSlot(){
    var s = document.getElementById('pcr-annotations');
    if (!s){
      s = document.createElement('script');
      s.id = 'pcr-annotations';
      s.type = 'application/json';
      document.body.appendChild(s);
    }
    s.textContent = JSON.stringify(buildPayload()).replace(/<\/script/gi, '<\\/script');
  }

  function persist(skipServer){
    state.updatedAt = Date.now();
    var payload = buildPayload();
    try { localStorage.setItem(storageKey(), JSON.stringify(payload)); } catch(e){}
    writeEmbeddedSlot();
    if (!skipServer && state.serverOnline){
      scheduleServerSync();
    }
  }

  function scheduleServerSync(){
    clearTimeout(state.syncTimer);
    setStatus('正在同步到本地 notes.md …', true);
    state.syncTimer = setTimeout(function(){
      var payload = buildPayload();
      payload.docPath = decodeURIComponent(location.pathname || '');
      payload.markdown = generateMarkdown();
      fetch('/api/notes', {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify(payload)
      }).then(function(r){
        if (!r.ok) throw new Error('HTTP ' + r.status);
        return r.json();
      }).then(function(res){
        setStatus('已自动落盘：' + (res.mdName || 'notes.md'), true);
      }).catch(function(){
        setStatus('本地服务同步失败（已保存在浏览器缓存）', false);
      });
    }, 280);
  }

  function probeLocalServer(onDone){
    if (location.protocol !== 'http:' && location.protocol !== 'https:'){
      state.serverOnline = false;
      setStatus('离线模式 · 实时存于浏览器，可保存含批注 HTML', false);
      onDone(null);
      return;
    }
    var ctrl = window.AbortController ? new AbortController() : null;
    var tm = setTimeout(function(){ if (ctrl) ctrl.abort(); }, 1200);
    fetch('/api/health', { signal: ctrl ? ctrl.signal : undefined })
      .then(function(r){ clearTimeout(tm); return r.ok ? r.json() : null; })
      .then(function(h){
        if (!h || !h.ok){ onDone(null); return; }
        state.serverOnline = true;
        setStatus('已连接本地服务 · 批注自动写入 notes.json & notes.md', true);
        var url = '/api/notes?paper_id=' + encodeURIComponent(state.paperId)
          + '&doc=' + encodeURIComponent(decodeURIComponent(location.pathname || ''));
        return fetch(url).then(function(r){ return r.ok ? r.json() : null; });
      })
      .then(function(data){ onDone(data || null); })
      .catch(function(){
        clearTimeout(tm);
        state.serverOnline = false;
        setStatus('静态网页模式 · 实时存于浏览器，可保存含批注 HTML', false);
        onDone(null);
      });
  }

  function setStatus(text, online){
    var el = document.getElementById('pcr-status');
    if (!el) return;
    el.className = 'pd-status' + (online ? ' online' : '');
    el.innerHTML = '<span class="dot"></span><span>' + escHtml(text) + '</span>';
  }

  /* ---------------- Markdown 生成 & 自包含 HTML 导出 ---------------- */
  function groupItemsBySection(items){
    var order = [];
    document.querySelectorAll('article section[id]').forEach(function(s){ order.push(s.id); });
    var groups = {}, groupOrder = [];
    items.forEach(function(it){
      var sid = it.sectionId || 'top';
      if (!groups[sid]){
        groups[sid] = { id: sid, title: it.sectionTitle || sid, items: [] };
        groupOrder.push(sid);
      }
      groups[sid].items.push(it);
    });
    groupOrder.sort(function(a, b){
      var ia = order.indexOf(a), ib = order.indexOf(b);
      if (ia === -1 && ib === -1) return 0;
      if (ia === -1) return -1;
      if (ib === -1) return 1;
      return ia - ib;
    });
    return groupOrder.map(function(id){ return groups[id]; });
  }

  function generateMarkdown(){
    var lines = [];
    lines.push('# ' + state.paperTitle + ' · 阅读批注');
    lines.push('');
    lines.push('- 论文标识：`' + state.paperId + '`');
    lines.push('- 批注数量：' + state.items.length + ' 条');
    lines.push('- 更新时间：' + fmtTime(state.updatedAt || Date.now()));
    lines.push('');
    if (!state.items.length){
      lines.push('> 暂无划线或批注。');
      return lines.join('\n') + '\n';
    }
    groupItemsBySection(state.items).forEach(function(g){
      lines.push('## ' + g.title);
      lines.push('');
      g.items.forEach(function(it){
        var tag = it.kind === 'block' ? '[卡片]' : '[' + (COLOR_LABEL[it.color] || '黄') + ']';
        var q = String(it.exact || '').replace(/\s+/g, ' ').trim();
        lines.push('> ' + tag + ' ' + q);
        if (it.note && it.note.trim()){
          lines.push('');
          lines.push('**批注**：' + it.note.trim());
        }
        lines.push('');
      });
    });
    return lines.join('\n');
  }

  function buildSelfContainedHtml(){
    // 1) 在克隆 DOM 上清理运行态元素并还原 KaTeX 源码，避免下次打开二次渲染乱码
    writeEmbeddedSlot();
    var clone = document.documentElement.cloneNode(true);

    // 移除所有运行态 UI
    clone.querySelectorAll('.pcr-ui, .pcr-block-btn, #pcr-print-notes').forEach(function(n){ n.remove(); });
    // 重置顶栏按钮状态
    var tbtn = clone.querySelector('#pcr-toggle');
    if (tbtn) tbtn.classList.remove('on');
    var cnt = clone.querySelector('#pcr-count');
    if (cnt){ cnt.textContent = ''; cnt.hidden = true; }

    // 剥离 <mark class="pcr-hl">，让下次加载时从 #pcr-annotations 干净重绘
    var marks = [].slice.call(clone.querySelectorAll('mark.pcr-hl'));
    for (var i = marks.length - 1; i >= 0; i--){
      var m = marks[i], p = m.parentNode;
      if (!p) continue;
      while (m.firstChild) p.insertBefore(m.firstChild, m);
      p.removeChild(m);
    }

    // 还原 KaTeX 原始 TeX 源码（防止二次渲染乱码）
    clone.querySelectorAll('.math.tex[data-tex], .sym-tex[data-tex]').forEach(function(el){
      el.textContent = el.getAttribute('data-tex');
      el.classList.remove('rendered');
    });

    // 重置进度条与灯箱
    var prog = clone.querySelector('#prog');
    if (prog) prog.style.width = '';
    var lb = clone.querySelector('#lb');
    if (lb) lb.classList.remove('on');

    return '<!DOCTYPE html>\n' + clone.outerHTML;
  }

  function downloadFile(filename, content, mime){
    var blob = new Blob([content], { type: mime });
    var url = URL.createObjectURL(blob);
    var a = document.createElement('a');
    a.href = url;
    a.download = filename;
    document.body.appendChild(a);
    a.click();
    setTimeout(function(){ URL.revokeObjectURL(url); a.remove(); }, 1000);
  }

  function saveAnnotatedHtml(){
    var html = buildSelfContainedHtml();
    var curName = decodeURIComponent((location.pathname || '').split('/').pop() || (state.paperId + '-含批注.html'));
    if (!curName.endsWith('.html')) curName = state.paperId + '-含批注.html';
    if (window.showSaveFilePicker){
      window.showSaveFilePicker({
        suggestedName: curName,
        types: [{ description: 'HTML 文件', accept: { 'text/html': ['.html'] } }]
      }).then(function(handle){
        return handle.createWritable().then(function(w){
          return w.write(html).then(function(){ return w.close(); });
        });
      }).then(function(){
        showToast('已保存含批注的 HTML 文件');
      }).catch(function(err){
        if (err && err.name === 'AbortError') return;
        downloadFile(curName, html, 'text/html;charset=utf-8');
        showToast('已下载含批注 HTML 副本');
      });
    } else {
      downloadFile(curName, html, 'text/html;charset=utf-8');
      showToast('已下载含批注 HTML 副本');
    }
  }

  /* ---------------- UI 构造 ---------------- */
  function buildUI(){
    // 1) 顶栏接入「批注」按钮
    var topbar = document.querySelector('.topbar');
    var toggleBtn = document.getElementById('pcr-toggle');
    if (!toggleBtn && topbar){
      toggleBtn = document.createElement('button');
      toggleBtn.type = 'button';
      toggleBtn.id = 'pcr-toggle';
      toggleBtn.className = 'btn';
      toggleBtn.innerHTML = '批注 <span class="pcr-badge" id="pcr-count" hidden>0</span>';
      var prog = topbar.querySelector('#prog');
      topbar.insertBefore(toggleBtn, prog || null);
    }
    if (toggleBtn){
      toggleBtn.addEventListener('click', function(){ toggleDrawer(); });
    }

    // 2) 划词悬浮气泡条
    var pop = document.createElement('div');
    pop.id = 'pcr-pop';
    pop.className = 'pcr-ui';
    pop.innerHTML =
      COLORS.map(function(c){
        return '<button type="button" class="pcr-dot" data-c="' + c + '" title="' + COLOR_LABEL[c] + '色划线"></button>';
      }).join('') +
      '<span class="pcr-sep"></span>' +
      '<button type="button" class="pcr-act" id="pcr-style-btn" title="切换荧光底色 / 下划线">底色</button>' +
      '<button type="button" class="pcr-act" id="pcr-note-btn">批注</button>' +
      '<button type="button" class="pcr-act" id="pcr-copy-btn">复制</button>';
    document.body.appendChild(pop);

    // 3) 批注编辑弹框
    var ed = document.createElement('div');
    ed.id = 'pcr-editor';
    ed.className = 'pcr-ui';
    ed.innerHTML =
      '<div class="pe-quote" id="pe-quote"></div>' +
      '<div class="pe-row">' +
        COLORS.map(function(c){
          return '<button type="button" class="pe-dot" data-c="' + c + '" title="' + COLOR_LABEL[c] + '色"></button>';
        }).join('') +
        '<span style="flex:1"></span>' +
        '<button type="button" class="pe-style" data-s="bg">底色</button>' +
        '<button type="button" class="pe-style" data-s="ul">下划线</button>' +
      '</div>' +
      '<textarea id="pe-text" placeholder="写下你的批注、疑问或想法…（Ctrl+Enter 保存）"></textarea>' +
      '<div class="pe-foot">' +
        '<button type="button" class="pe-btn danger" id="pe-del">删除</button>' +
        '<div style="display:flex;gap:6px">' +
          '<button type="button" class="pe-btn" id="pe-cancel">取消</button>' +
          '<button type="button" class="pe-btn primary" id="pe-save">保存</button>' +
        '</div>' +
      '</div>';
    document.body.appendChild(ed);

    // 4) 右侧批注抽屉
    var drawer = document.createElement('aside');
    drawer.id = 'pcr-drawer';
    drawer.className = 'pcr-ui';
    drawer.innerHTML =
      '<div class="pd-head">' +
        '<span class="pd-title">阅读批注</span>' +
        '<span class="pd-spacer"></span>' +
        '<button type="button" class="pd-close" id="pd-close" title="关闭">&times;</button>' +
        '<div class="pd-status" id="pcr-status"><span class="dot"></span><span>初始化中…</span></div>' +
      '</div>' +
      '<div class="pd-tools">' +
        '<input type="search" id="pd-search" placeholder="筛选划线或批注…">' +
        '<button type="button" class="pd-chip on" data-f="all">全部</button>' +
        '<button type="button" class="pd-chip" data-f="note">仅批注</button>' +
      '</div>' +
      '<div class="pd-list" id="pd-list"></div>' +
      '<div class="pd-foot">' +
        '<button type="button" class="full" id="pd-save-html">保存含批注 HTML</button>' +
        '<button type="button" id="pd-export-md">导出 Markdown</button>' +
        '<button type="button" id="pd-copy-md">复制 Markdown</button>' +
        '<button type="button" id="pd-export-json">导出 JSON</button>' +
        '<button type="button" id="pd-import-json">导入 JSON</button>' +
      '</div>' +
      '<input type="file" id="pd-file" accept=".json,application/json" hidden>';
    document.body.appendChild(drawer);

    // 5) 轻提示 + 打印批注容器
    var toast = document.createElement('div');
    toast.id = 'pcr-toast';
    toast.className = 'pcr-ui';
    document.body.appendChild(toast);

    var art = document.querySelector('article');
    if (art && !document.getElementById('pcr-print-notes')){
      var pn = document.createElement('div');
      pn.id = 'pcr-print-notes';
      art.appendChild(pn);
    }

    bindEvents();
  }

  /* ---------------- 交互逻辑 ---------------- */
  /* 复制文本：优先 Clipboard API，不可用时退回 execCommand（Safari 在 file:// 下没有前者） */
  function copyText(txt, okMsg, onFail){
    function manual(){
      var ta = document.createElement('textarea');
      ta.value = txt;
      ta.setAttribute('readonly', '');
      ta.style.cssText = 'position:fixed;top:-9999px;left:-9999px;opacity:0';
      document.body.appendChild(ta);
      ta.select();
      var ok = false;
      try { ok = document.execCommand('copy'); } catch(e){}
      document.body.removeChild(ta);
      return ok;
    }
    function fail(){
      if (manual()) showToast(okMsg);
      else if (onFail) onFail();
      else showToast('复制失败，请手动选择文字');
    }
    if (navigator.clipboard && navigator.clipboard.writeText){
      navigator.clipboard.writeText(txt).then(function(){ showToast(okMsg); }, fail);
    } else {
      fail();
    }
  }

  function positionPopup(el, rect){
    el.classList.add('on');
    var ew = el.offsetWidth || 260;
    var eh = el.offsetHeight || 42;
    var art = document.querySelector('article');
    var ar = art ? art.getBoundingClientRect() : null;
    var dr = document.getElementById('pcr-drawer');
    var used = dr && dr.classList.contains('on') ? (dr.offsetWidth || 348) : 0;
    var left, top;
    if (ar && window.innerWidth - used - ar.right >= ew + 16){
      /* 正文右侧有留白：贴正文外沿，完全不压字 */
      left = ar.right + 12;
      top = Math.max(60, Math.min(window.innerHeight - eh - 12, rect.top));
    } else {
      left = rect.left + rect.width / 2 - ew / 2;
      left = Math.max(12, Math.min(window.innerWidth - used - ew - 12, left));
      top = rect.top - eh - 10;
      if (top < 60) top = Math.min(window.innerHeight - eh - 12, rect.bottom + 10);
    }
    el.style.left = Math.round(left) + 'px';
    el.style.top = Math.round(top) + 'px';
  }

  function hidePop(){
    var pop = document.getElementById('pcr-pop');
    if (pop) pop.classList.remove('on');
    state.pendingRange = null;
  }

  function hideEditor(){
    var ed = document.getElementById('pcr-editor');
    if (ed) ed.classList.remove('on');
    state.editingId = null;
    state.editingBlockTarget = null;
  }

  function toggleDrawer(force){
    var d = document.getElementById('pcr-drawer');
    var btn = document.getElementById('pcr-toggle');
    if (!d) return;
    var open = typeof force === 'boolean' ? force : !d.classList.contains('on');
    d.classList.toggle('on', open);
    if (btn) btn.classList.toggle('on', open);
    if (open) renderDrawer();
    shiftForDrawer(open);
  }

  /* 抽屉打开时：目录收窄 + 正文让开。按实际重叠量算，不写死像素。 */
  function shiftForDrawer(open){
    var art = document.querySelector('article');
    if (!art) return;
    var body = document.body;
    if (!open){
      body.classList.remove('pcr-drawer-open');
      art.style.transform = '';
      return;
    }
    /* 先在「未收缩、未位移」的状态下量基准，再按目录收缩量推算终态 */
    var keep = art.style.transition;
    art.style.transition = 'none';
    art.style.transform = 'none';
    var a = art.getBoundingClientRect();      // 读取会强制同步布局，拿到真实基准
    var aside = document.querySelector('aside');
    var cs = getComputedStyle(document.documentElement);
    var minW = parseFloat(cs.getPropertyValue('--aside-w-min')) || 212;
    var delta = aside && aside.offsetWidth ? Math.max(0, aside.offsetWidth - minW) : 0;
    var aLeft = a.left - delta / 2;           // 目录收窄后，居中位置左移一半
    var aRight = a.right - delta / 2;
    var d = document.getElementById('pcr-drawer');
    var dx = 0;
    if (d && d.offsetWidth){
      var room = aLeft - (aside && aside.offsetWidth ? aside.getBoundingClientRect().right - delta : 0) - 6;
      var need = Math.ceil(aRight + 16 - d.getBoundingClientRect().left);
      dx = Math.max(0, Math.min(need, Math.max(0, room)));
    }
    body.classList.add('pcr-drawer-open');
    art.style.transition = keep;              // 恢复过渡，位移才有动画
    art.style.transform = dx ? 'translateX(-' + dx + 'px)' : '';
  }

  function updateTopCount(){
    var c = document.getElementById('pcr-count');
    if (!c) return;
    c.textContent = String(state.items.length);
    c.hidden = state.items.length === 0;
  }

  function createTextItem(color, openNoteAfter){
    if (!state.pendingRange) return;
    var anchor = rangeToAnchor(state.pendingRange);
    var rect = state.pendingRange.getBoundingClientRect();
    if (!anchor){
      showToast('无法在此处划线（请避开公式主体）');
      hidePop();
      return;
    }
    var now = Date.now();
    var item = {
      id: uid(),
      kind: 'text',
      blockId: anchor.blockId,
      sectionId: anchor.sectionId,
      sectionTitle: anchor.sectionTitle,
      exact: anchor.exact,
      prefix: anchor.prefix,
      suffix: anchor.suffix,
      startOffset: anchor.startOffset,
      endOffset: anchor.endOffset,
      color: color || 'yellow',
      style: state.defaultStyle,
      note: '',
      createdAt: now,
      updatedAt: now
    };
    state.items.push(item);
    applyTextHighlight(item);
    persist(false);
    renderDrawer();
    updateTopCount();
    try { window.getSelection().removeAllRanges(); } catch(e){}
    hidePop();
    if (openNoteAfter){
      openEditorForItem(item.id, rect);
    } else {
      showToast('已划线');
    }
  }

  function syncEditorButtons(color, style, isBlock){
    var ed = document.getElementById('pcr-editor');
    ed.querySelectorAll('.pe-dot').forEach(function(b){
      b.classList.toggle('on', b.getAttribute('data-c') === color);
    });
    ed.querySelectorAll('.pe-style').forEach(function(b){
      b.style.display = isBlock ? 'none' : '';
      b.classList.toggle('on', b.getAttribute('data-s') === style);
    });
  }

  function openEditorForItem(id, rect){
    var item = state.items.find(function(x){ return x.id === id; });
    if (!item) return;
    hidePop();
    state.editingId = id;
    state.editingBlockTarget = null;
    var ed = document.getElementById('pcr-editor');
    document.getElementById('pe-quote').textContent = item.exact;
    var ta = document.getElementById('pe-text');
    ta.value = item.note || '';
    document.getElementById('pe-del').style.display = '';
    ed.setAttribute('data-c', item.color || 'yellow');
    ed.setAttribute('data-s', item.style || 'bg');
    syncEditorButtons(item.color || 'yellow', item.style || 'bg', item.kind === 'block');
    positionPopup(ed, rect);
    ta.focus();
  }

  function openEditorForNewBlock(el, rect){
    hidePop();
    state.editingId = null;
    state.editingBlockTarget = el;
    var ed = document.getElementById('pcr-editor');
    document.getElementById('pe-quote').textContent = getBlockLabel(el);
    var ta = document.getElementById('pe-text');
    ta.value = '';
    document.getElementById('pe-del').style.display = 'none';
    ed.setAttribute('data-c', 'blue');
    ed.setAttribute('data-s', 'bg');
    syncEditorButtons('blue', 'bg', true);
    positionPopup(ed, rect);
    ta.focus();
  }

  function saveEditor(){
    var ed = document.getElementById('pcr-editor');
    var color = ed.getAttribute('data-c') || 'yellow';
    var style = ed.getAttribute('data-s') || 'bg';
    var note = document.getElementById('pe-text').value.trim();

    if (state.editingId){
      var item = state.items.find(function(x){ return x.id === state.editingId; });
      if (item){
        item.color = color;
        item.style = style;
        item.note = note;
        item.updatedAt = Date.now();
        if (item.kind === 'text'){
          document.querySelectorAll('mark.pcr-hl[data-pcr-id="' + item.id + '"]').forEach(function(m){
            m.setAttribute('data-color', color);
            m.setAttribute('data-style', style);
            m.setAttribute('data-has-note', note ? '1' : '0');
          });
        }
        persist(false);
        updateBlockButtons();
        renderDrawer();
        showToast('批注已保存');
      }
    } else if (state.editingBlockTarget){
      if (!note){
        showToast('请输入批注内容');
        return;
      }
      var el = state.editingBlockTarget;
      var sec = findSectionInfo(el);
      var now = Date.now();
      state.items.push({
        id: uid(),
        kind: 'block',
        blockId: el.getAttribute('data-bid'),
        sectionId: sec.sectionId,
        sectionTitle: sec.sectionTitle,
        exact: getBlockLabel(el),
        color: color,
        style: 'bg',
        note: note,
        createdAt: now,
        updatedAt: now
      });
      persist(false);
      updateBlockButtons();
      renderDrawer();
      updateTopCount();
      showToast('已添加卡片批注');
    }
    hideEditor();
  }

  function deleteItem(id){
    var idx = state.items.findIndex(function(x){ return x.id === id; });
    if (idx === -1) return;
    var item = state.items[idx];
    state.items.splice(idx, 1);
    state.deletedIds[id] = Date.now();
    if (item.kind === 'text') unwrapHighlight(id);
    persist(false);
    updateBlockButtons();
    renderDrawer();
    updateTopCount();
    showToast('已删除');
  }

  function jumpToItem(id){
    var item = state.items.find(function(x){ return x.id === id; });
    if (!item) return;
    var target = item.kind === 'text'
      ? document.querySelector('mark.pcr-hl[data-pcr-id="' + id + '"]')
      : resolveContainer(item.blockId);
    if (!target){
      showToast('未定位到正文位置');
      return;
    }
    // 如果在折叠的 <details> 里，先自动展开
    var cur = target.parentElement;
    while (cur){
      if (cur.tagName === 'DETAILS') cur.open = true;
      cur = cur.parentElement;
    }
    target.scrollIntoView({ behavior: 'smooth', block: 'center' });
    target.classList.remove('pcr-flash');
    void target.offsetWidth;
    target.classList.add('pcr-flash');
    setTimeout(function(){ target.classList.remove('pcr-flash'); }, 2400);
  }

  function renderDrawer(){
    var list = document.getElementById('pd-list');
    if (!list) return;
    var q = state.query.trim().toLowerCase();
    var filtered = state.items.filter(function(it){
      if (state.filter === 'note' && !(it.note && it.note.trim())) return false;
      if (q){
        var hay = ((it.exact || '') + ' ' + (it.note || '') + ' ' + (it.sectionTitle || '')).toLowerCase();
        if (hay.indexOf(q) === -1) return false;
      }
      return true;
    });

    if (!filtered.length){
      list.innerHTML = '<div class="pd-empty">' +
        (state.items.length
          ? '没有匹配的划线或批注。'
          : '在正文里<b>选中任意文字</b>即可划线或写批注；<br>鼠标移到公式卡或图片右上角也可添加卡片批注。') +
        '</div>';
      return;
    }

    var html = [];
    groupItemsBySection(filtered).forEach(function(g){
      html.push('<div class="pd-sec-h">' + escHtml(g.title) + '</div>');
      g.items.forEach(function(it){
        html.push(
          '<div class="pd-card" data-id="' + escHtml(it.id) + '" data-color="' + escHtml(it.color || 'yellow') + '">' +
            '<div class="pc-meta">' +
              '<span class="pc-tag">' + (it.kind === 'block' ? '卡片' : (it.style === 'ul' ? '下划线' : '划线')) + '</span>' +
              '<span>' + escHtml(fmtTime(it.updatedAt || it.createdAt)) + '</span>' +
            '</div>' +
            '<div class="pc-quote">' + escHtml(it.exact) + '</div>' +
            (it.note && it.note.trim() ? '<div class="pc-note">' + escHtml(it.note) + '</div>' : '') +
            '<div class="pc-ops">' +
              '<button type="button" class="edit" data-id="' + escHtml(it.id) + '">编辑</button>' +
              '<button type="button" class="del" data-id="' + escHtml(it.id) + '">删除</button>' +
            '</div>' +
          '</div>'
        );
      });
    });
    list.innerHTML = html.join('');
  }

  function renderPrintSummary(){
    var pn = document.getElementById('pcr-print-notes');
    if (!pn) return;
    if (!state.items.length){
      pn.classList.remove('has-items');
      pn.innerHTML = '';
      return;
    }
    var html = ['<h2>阅读批注汇总（共 ' + state.items.length + ' 条）</h2>'];
    groupItemsBySection(state.items).forEach(function(g){
      html.push('<h3>' + escHtml(g.title) + '</h3>');
      g.items.forEach(function(it){
        html.push(
          '<div class="pp-item">' +
            '<div>「' + escHtml(it.exact) + '」</div>' +
            (it.note && it.note.trim() ? '<div class="pp-note"><b>批注：</b>' + escHtml(it.note) + '</div>' : '') +
          '</div>'
        );
      });
    });
    pn.innerHTML = html.join('');
    pn.classList.add('has-items');
  }

  function bindEvents(){
    var pop = document.getElementById('pcr-pop');
    var ed = document.getElementById('pcr-editor');

    // 窗口尺寸变化时重算正文让位
    window.addEventListener('resize', function(){
      var d = document.getElementById('pcr-drawer');
      if (d && d.classList.contains('on')) shiftForDrawer(true);
    });

    // 正文划词检测
    document.addEventListener('mouseup', function(ev){
      if (ev.target && ev.target.closest && ev.target.closest('.pcr-ui')) return;
      setTimeout(function(){
        var sel = window.getSelection();
        if (!sel || sel.isCollapsed || !sel.rangeCount) { hidePop(); return; }
        var txt = sel.toString().trim();
        if (!txt) { hidePop(); return; }
        var range = sel.getRangeAt(0);
        var art = document.querySelector('article');
        if (!art || !art.contains(range.commonAncestorContainer)) { hidePop(); return; }
        var rect = range.getBoundingClientRect();
        if (!rect || (rect.width === 0 && rect.height === 0)) { hidePop(); return; }
        state.pendingRange = range.cloneRange();
        hideEditor();
        positionPopup(pop, rect);
      }, 10);
    });

    // 防止点击气泡条导致选区被清掉
    pop.addEventListener('mousedown', function(ev){ ev.preventDefault(); });
    pop.addEventListener('click', function(ev){
      var dot = ev.target.closest('.pcr-dot');
      if (dot){ createTextItem(dot.getAttribute('data-c'), false); return; }
      if (ev.target.id === 'pcr-style-btn'){
        state.defaultStyle = state.defaultStyle === 'bg' ? 'ul' : 'bg';
        ev.target.textContent = state.defaultStyle === 'bg' ? '底色' : '下划线';
        ev.target.classList.toggle('on', state.defaultStyle === 'ul');
        return;
      }
      if (ev.target.id === 'pcr-note-btn'){ createTextItem('yellow', true); return; }
      if (ev.target.id === 'pcr-copy-btn'){
        var txt = state.pendingRange ? state.pendingRange.toString() : '';
        if (txt) copyText(txt, '已复制选中文字');
        hidePop();
      }
    });

    // 点击已有高亮弹出编辑器
    document.addEventListener('click', function(ev){
      if (ev.target && ev.target.closest && ev.target.closest('.pcr-ui')) return;
      var mark = ev.target && ev.target.closest ? ev.target.closest('mark.pcr-hl') : null;
      if (mark){
        var sel = window.getSelection();
        if (sel && !sel.isCollapsed) return; // 正在重新划词，不干扰
        ev.stopPropagation();
        openEditorForItem(mark.getAttribute('data-pcr-id'), mark.getBoundingClientRect());
        return;
      }
      hideEditor();
    });

    // 编辑器事件
    ed.addEventListener('click', function(ev){
      var d = ev.target.closest('.pe-dot');
      if (d){
        ed.setAttribute('data-c', d.getAttribute('data-c'));
        syncEditorButtons(d.getAttribute('data-c'), ed.getAttribute('data-s') || 'bg',
          Boolean(state.editingBlockTarget) || (state.items.find(function(x){ return x.id === state.editingId; }) || {}).kind === 'block');
        return;
      }
      var s = ev.target.closest('.pe-style');
      if (s){
        ed.setAttribute('data-s', s.getAttribute('data-s'));
        syncEditorButtons(ed.getAttribute('data-c') || 'yellow', s.getAttribute('data-s'), false);
        return;
      }
      if (ev.target.id === 'pe-save'){ saveEditor(); return; }
      if (ev.target.id === 'pe-cancel'){ hideEditor(); return; }
      if (ev.target.id === 'pe-del'){
        var id = state.editingId;
        hideEditor();
        if (id) deleteItem(id);
      }
    });
    document.getElementById('pe-text').addEventListener('keydown', function(ev){
      if ((ev.ctrlKey || ev.metaKey) && ev.key === 'Enter'){ ev.preventDefault(); saveEditor(); }
      if (ev.key === 'Escape'){ hideEditor(); }
    });

    // 抽屉交互
    document.getElementById('pd-close').addEventListener('click', function(){ toggleDrawer(false); });
    document.getElementById('pd-search').addEventListener('input', function(ev){
      state.query = ev.target.value || '';
      renderDrawer();
    });
    document.querySelectorAll('#pcr-drawer .pd-chip').forEach(function(ch){
      ch.addEventListener('click', function(){
        document.querySelectorAll('#pcr-drawer .pd-chip').forEach(function(x){ x.classList.remove('on'); });
        ch.classList.add('on');
        state.filter = ch.getAttribute('data-f');
        renderDrawer();
      });
    });
    document.getElementById('pd-list').addEventListener('click', function(ev){
      var editBtn = ev.target.closest('button.edit');
      if (editBtn){
        ev.stopPropagation();
        var id = editBtn.getAttribute('data-id');
        jumpToItem(id);
        setTimeout(function(){ openEditorForItem(id, editBtn.getBoundingClientRect()); }, 180);
        return;
      }
      var delBtn = ev.target.closest('button.del');
      if (delBtn){
        ev.stopPropagation();
        deleteItem(delBtn.getAttribute('data-id'));
        return;
      }
      var card = ev.target.closest('.pd-card');
      if (card) jumpToItem(card.getAttribute('data-id'));
    });

    // 底部导出/导入按钮
    document.getElementById('pd-save-html').addEventListener('click', saveAnnotatedHtml);
    document.getElementById('pd-export-md').addEventListener('click', function(){
      downloadFile(state.paperId + '-notes.md', generateMarkdown(), 'text/markdown;charset=utf-8');
      showToast('已导出 Markdown 笔记');
    });
    document.getElementById('pd-copy-md').addEventListener('click', function(){
      var md = generateMarkdown();
      copyText(md, 'Markdown 已复制到剪贴板', function(){
        downloadFile(state.paperId + '-notes.md', md, 'text/markdown;charset=utf-8');
      });
    });
    document.getElementById('pd-export-json').addEventListener('click', function(){
      downloadFile(state.paperId + '-notes.json', JSON.stringify(buildPayload(), null, 2), 'application/json;charset=utf-8');
      showToast('已导出 JSON 备份');
    });
    var fileIn = document.getElementById('pd-file');
    document.getElementById('pd-import-json').addEventListener('click', function(){ fileIn.click(); });
    fileIn.addEventListener('change', function(){
      var f = fileIn.files && fileIn.files[0];
      if (!f) return;
      var reader = new FileReader();
      reader.onload = function(){
        try {
          var parsed = JSON.parse(reader.result);
          var incoming = Array.isArray(parsed) ? { updatedAt: Date.now(), items: parsed } : parsed;
          if (!incoming || !Array.isArray(incoming.items)) throw new Error('bad format');
          // 显式导入备份时，允许恢复之前删掉的条目
          incoming.items.forEach(function(it){ if (it && it.id) delete state.deletedIds[it.id]; });
          var merged = mergeDatasets([buildPayload(), incoming]);
          state.items = merged.items;
          state.deletedIds = merged.deletedIds || {};
          rerenderAllHighlights();
          persist(false);
          showToast('已导入并合并（当前共 ' + state.items.length + ' 条）');
        } catch(e){
          showToast('JSON 格式无效');
        }
        fileIn.value = '';
      };
      reader.readAsText(f, 'utf-8');
    });

    document.addEventListener('keydown', function(ev){
      if (ev.key === 'Escape'){ hidePop(); hideEditor(); }
    });
    window.addEventListener('beforeprint', renderPrintSummary);
  }

  /* ---------------- 启动入口 ---------------- */
  function init(){
    var meta = getPaperMeta();
    state.paperId = meta.paperId;
    state.paperTitle = meta.paperTitle;
    ensureBlockIds();
    buildUI();
    installBlockButtons();

    var embedded = readEmbeddedData();
    var local = readLocalData();
    var initial = mergeDatasets([embedded, local]);
    state.items = initial.items;
    state.deletedIds = initial.deletedIds || {};
    state.updatedAt = initial.updatedAt;
    rerenderAllHighlights();

    // 探测本地服务（路线 B），若在线则与服务端 notes.json 合并并反向补同步
    probeLocalServer(function(remote){
      if (!state.serverOnline) return;
      var merged = mergeDatasets([buildPayload(), remote]);
      var changed = JSON.stringify(merged.items) !== JSON.stringify(state.items)
        || JSON.stringify(merged.deletedIds) !== JSON.stringify(state.deletedIds);
      if (changed){
        state.items = merged.items;
        state.deletedIds = merged.deletedIds || {};
        state.updatedAt = merged.updatedAt || Date.now();
        rerenderAllHighlights();
        try { localStorage.setItem(storageKey(), JSON.stringify(buildPayload())); } catch(e){}
        writeEmbeddedSlot();
      }
      // 如果本地有更新或远端缺少条目/删除记录，则顺手同步落盘
      var remoteItems = (remote && Array.isArray(remote.items)) ? remote.items : [];
      if (JSON.stringify(remoteItems) !== JSON.stringify(state.items)){
        scheduleServerSync();
      }
    });
  }

  if (document.readyState === 'loading'){
    document.addEventListener('DOMContentLoaded', function(){ setTimeout(init, 0); });
  } else {
    setTimeout(init, 0);
  }
})();
