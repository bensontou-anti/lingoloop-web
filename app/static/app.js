(() => {
  'use strict';

  const LANG_NAMES = {
    en: 'English',
    nl: 'Dutch',
    'zh-Hans': 'Mandarin',
    'zh-Hant': 'Mandarin (Trad.)',
    yue: 'Cantonese',
  };

  const SPEECH_LOCALES = {
    en: 'en-GB',
    nl: 'nl-NL',
    'zh-Hans': 'zh-CN',
    'zh-Hant': 'zh-TW',
    yue: 'zh-HK',
  };

  const INTEREST_OPTIONS = [
    { id: 'daily', label: 'Daily Life' },
    { id: 'tech', label: 'Tech & AI' },
    { id: 'cooking', label: 'Cooking' },
    { id: 'travel', label: 'Travel' },
    { id: 'music', label: 'Music' },
    { id: 'business', label: 'Business' },
  ];

  // ---------- Chinese Pinyin / Jyutping Ruby Alignment ----------
  const HANZI_CHAR_RE = /[\u4e00-\u9fff\u3400-\u4dbf]/;
  const PINYIN_SYLLABLE_SET = new Set(
    (
      'a o e ai ei ao ou an en ang eng er ' +
      'ba bo bai bei bao ban ben bang beng bi bie biao bian bin bing bu ' +
      'pa po pai pei pao pou pan pen pang peng pi pie piao pian pin ping pu ' +
      'ma mo me mai mei mao mou man men mang meng mi mie miao miu mian min ming mu ' +
      'fa fo fei fou fan fen fang feng fu ' +
      'da de dai dei dao dou dan den dang deng di dia die diao diu dian ding dong du duo dui duan dun ' +
      'ta te tai tei tao tou tan tang teng ti tie tiao tian ting tong tu tuo tui tuan tun ' +
      'na ne nai nei nao nou nan nen nang neng ni nie niao niu nian nin niang ning nong nu nuo nuan nv nve ' +
      'la le lo lai lei lao lou lan lang leng li lia lie liao liu lian lin liang ling long lu luo luan lun lv lve ' +
      'ga ge gai gei gao gou gan gen gang geng gong gu gua guo guai gui guan gun guang ' +
      'ka ke kai kei kao kou kan ken kang keng kong ku kua kuo kuai kui kuan kun kuang ' +
      'ha he hai hei hao hou han hen hang heng hong hu hua huo huai hui huan hun huang ' +
      'ji jia jie jiao jiu jian jin jiang jing jiong ju jue juan jun ' +
      'qi qia qie qiao qiu qian qin qiang qing qiong qu que quan qun ' +
      'xi xia xie xiao xiu xian xin xiang xing xiong xu xue xuan xun ' +
      'zha zhe zhi zhai zhei zhao zhou zhan zhen zhang zheng zhong zhu zhua zhuo zhuai zhui zhuan zhun zhuang ' +
      'cha che chi chai chao chou chan chen chang cheng chong chu chua chuo chuai chui chuan chun chuang ' +
      'sha she shi shai shei shao shou shan shen shang sheng shu shua shuo shuai shui shuan shun shuang ' +
      're ri rao rou ran ren rang reng rong ru rua ruo rui ruan run ' +
      'za ze zi zai zei zao zou zan zen zang zeng zong zu zuo zui zuan zun ' +
      'ca ce ci cai cao cou can cen cang ceng cong cu cuo cui cuan cun ' +
      'sa se si sai sao sou san sen sang seng song su suo sui suan sun ' +
      'ya yo ye yai yao you yan yang ying yong yi yin yu yue yuan yun ' +
      'wa wo wai wei wan wen wang weng wu ' +
      'm n ng hm hng'
    ).split(/\s+/)
  );

  const YUE_SYLLABLE_SET = (() => {
    const initials = [
      'ng', 'gw', 'kw', 'ch', 'sh', 'b', 'p', 'm', 'f', 'd', 't',
      'n', 'l', 'g', 'k', 'h', 'w', 'z', 'c', 's', 'j', 'y', '',
    ];
    const finals = [
      'aang', 'aai', 'aau', 'aam', 'aan', 'aap', 'aat', 'aak', 'aa',
      'ang', 'ai', 'au', 'am', 'an', 'ap', 'at', 'ak', 'a',
      'eung', 'euk', 'eoi', 'eui', 'eon', 'eot', 'eu',
      'eng', 'ei', 'em', 'ep', 'ek', 'e',
      'ing', 'iu', 'im', 'in', 'ip', 'it', 'ik', 'i',
      'ong', 'oi', 'ou', 'on', 'ot', 'ok', 'om', 'op', 'o',
      'ung', 'ui', 'un', 'ut', 'uk', 'u',
      'oeng', 'oek', 'oet', 'oen', 'oei', 'oe',
      'yuhn', 'yuht', 'yun', 'yut', 'yu', 'ye', 'ya',
      'ng', 'm',
    ];
    const set = new Set();
    for (const ini of initials) {
      for (const fin of finals) {
        if ((fin === 'm' || fin === 'ng') && ini !== '') continue;
        set.add(ini + fin);
        const m = fin.match(/^([aeiou]+)(.*)$/);
        if (m) set.add(ini + m[1] + 'h' + m[2]);
        if (fin === 'm' || fin === 'ng') set.add(fin + 'h');
      }
    }
    return set;
  })();

  function buildNormMap(clean) {
    let norm = '';
    const map = [0];
    for (let i = 0; i < clean.length; ) {
      const cp = clean.codePointAt(i);
      const ch = String.fromCodePoint(cp);
      const nextI = i + ch.length;
      const base = ch
        .replace(/[üǖǘǚǜÜǕǗǙǛ]/g, 'v')
        .normalize('NFD')
        .replace(/[\u0300-\u036f]/g, '')
        .toLowerCase();
      for (let k = 0; k < base.length; k += 1) {
        norm += base[k];
        map.push(nextI);
      }
      i = nextI;
    }
    return { norm, map };
  }

  function segmentPhoneticToken(rawToken, isCantonese) {
    const clean = rawToken.replace(
      /^[.,!?;:'"()[\]{}，。！？；：、“”‘’（）—…·/\\]+|[.,!?;:'"()[\]{}，。！？；：、“”‘’（）—…·/\\]+$/g,
      ''
    );
    if (!clean) return [];
    const subParts = clean.split(/['\-—…]+/).filter(Boolean);
    if (subParts.length > 1) {
      return subParts.flatMap((p) => segmentPhoneticToken(p, isCantonese));
    }

    const { norm, map } = buildNormMap(clean);
    if (!/^[a-z0-9]+$/.test(norm)) return [clean];
    if (/[1-6]/.test(norm)) {
      const numbered = clean.match(/[a-zA-Z]+[1-6]/g);
      if (numbered && numbered.join('').length === clean.length) return numbered;
    }

    const dict = isCantonese ? YUE_SYLLABLE_SET : PINYIN_SYLLABLE_SET;
    const n = norm.length;
    const dp = new Array(n + 1).fill(null);
    dp[0] = { count: 0, score: 0, prev: -1 };
    for (let i = 0; i < n; i += 1) {
      if (!dp[i]) continue;
      for (let j = i + 1; j <= Math.min(n, i + 7); j += 1) {
        const sub = norm.slice(i, j);
        if (dict.has(sub)) {
          const startsWithConsonant = /^[^aeiouvy]/.test(sub) ? 1 : 0;
          const candCount = dp[i].count + 1;
          const candScore = dp[i].score + startsWithConsonant;
          if (!dp[j] || candCount < dp[j].count || (candCount === dp[j].count && candScore > dp[j].score)) {
            dp[j] = { count: candCount, score: candScore, prev: i };
          }
        }
      }
    }
    if (!dp[n]) return [clean];

    const out = [];
    let cur = n;
    while (cur > 0) {
      const prev = dp[cur].prev;
      out.push(clean.slice(map[prev], map[cur]));
      cur = prev;
    }
    return out.reverse();
  }

  function splitChinesePhoneticSyllables(phoneticText, targetLang) {
    if (!phoneticText) return [];
    const isCantonese = targetLang === 'yue';
    return phoneticText
      .trim()
      .split(/[\s,，。！？；：、“”‘’（）—…]+/)
      .filter(Boolean)
      .flatMap((tok) => segmentPhoneticToken(tok, isCantonese));
  }

  function buildRubySubtitleHtml(targetText, phoneticText, targetLang) {
    if (!targetText || !phoneticText) return null;
    const chars = Array.from(targetText);
    const hanziCount = chars.filter((ch) => HANZI_CHAR_RE.test(ch)).length;
    if (hanziCount === 0) return null;
    const syllables = splitChinesePhoneticSyllables(phoneticText, targetLang);
    if (syllables.length !== hanziCount) return null;

    let sylIdx = 0;
    return chars
      .map((ch) => {
        if (HANZI_CHAR_RE.test(ch)) {
          const syl = syllables[sylIdx];
          sylIdx += 1;
          return `<ruby>${escapeHtml(ch)}<rt>${escapeHtml(syl)}</rt></ruby>`;
        }
        return escapeHtml(ch);
      })
      .join('');
  }

  const state = {
    view: 'discover',
    lastListView: 'discover',
    profile: null,
    videos: [],
    activeFilter: 'all',
    exploreLang: 'all',
    exploreCefr: 'all',
    sourceMode: 'target', // 'target' (Scenario 2) | 'native' (Scenario 1) | 'auto'
    currentVideo: null,
    currentSegments: [],
    currentSegmentIdx: 0,
    watchStage: 1, // 1 | 2 | 3 | 4 (practice)
    speed: 1,
    isPlaying: false,
    useYoutubeEmbed: false,
    ytPlayer: null,
    ytApiReady: false,
    currentTimeSec: 0,
    lastSpokenLineIdx: -1,
    pendingBuckets: new Set(),
    playTimer: null,
    syncTimer: null,
    exercises: null,
    activeSession: 1,
    questionIdx: 0,
    sessionScore: 0,
    questionAnswered: false,
    activeVocabId: null,
    auth: {
      authenticated: false,
      user: null,
      stats: {
        segments_started: 0,
        segments_completed: 0,
        words_mastered: 0,
      },
      testAccount: {
        email: 'test@lingoloop.app',
        password_hint: 'lingoloop123',
        display_name: 'Alex (Test Learner)',
      },
      mode: 'login',
    },
  };

  const AUTH_TOKEN_KEY = 'lingoloop_auth_token';

  // ---------- Helpers ----------
  function $(id) {
    return document.getElementById(id);
  }

  function getAuthToken() {
    try {
      return (localStorage.getItem(AUTH_TOKEN_KEY) || '').trim();
    } catch (_) {
      return '';
    }
  }

  function setAuthToken(token) {
    try {
      if (token) localStorage.setItem(AUTH_TOKEN_KEY, token);
      else localStorage.removeItem(AUTH_TOKEN_KEY);
    } catch (_) {}
  }

  function showToast(msg, durationMs = 3200) {
    const el = $('toast');
    if (!el) return;
    el.textContent = msg;
    el.hidden = false;
    clearTimeout(el._timer);
    el._timer = setTimeout(() => {
      el.hidden = true;
    }, durationMs);
  }

  async function api(path, options = {}) {
    const token = getAuthToken();
    const headers = { 'Content-Type': 'application/json', ...(options.headers || {}) };
    if (token && !headers.Authorization) {
      headers.Authorization = `Bearer ${token}`;
    }
    const res = await fetch(path, {
      ...options,
      headers,
    });
    const data = await res.json().catch(() => ({}));
    if (!res.ok) {
      const err = new Error(data.detail || `Request failed (${res.status})`);
      err.status = res.status;
      throw err;
    }
    return data;
  }

  function fmtSec(sec) {
    const s = Math.max(0, Math.floor(sec || 0));
    const m = Math.floor(s / 60);
    const rem = s % 60;
    return `${m}:${String(rem).padStart(2, '0')}`;
  }

  function escapeHtml(str) {
    return String(str || '')
      .replace(/&/g, '&amp;')
      .replace(/</g, '&lt;')
      .replace(/>/g, '&gt;')
      .replace(/"/g, '&quot;');
  }

  function speakText(text, langCode, rate = 1) {
    if (!text || !('speechSynthesis' in window)) return;
    try {
      window.speechSynthesis.cancel();
      const utter = new SpeechSynthesisUtterance(text);
      utter.lang = SPEECH_LOCALES[langCode] || 'en-US';
      utter.rate = rate;
      window.speechSynthesis.speak(utter);
    } catch (_) {}
  }

  const CHECK_ICON_SVG = '<svg width="13" height="13" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="3" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><polyline points="20 6 9 17 4 12"/></svg>';
  const LOCK_ICON_SVG = '<svg width="12" height="12" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2.4" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><rect x="3" y="11" width="18" height="11" rx="2" ry="2"/><path d="M7 11V7a5 5 0 0 1 10 0v4"/></svg>';
  const USER_ICON_SVG = '<svg width="14" height="14" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2.1" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><path d="M20 21v-2a4 4 0 0 0-4-4H8a4 4 0 0 0-4 4v2"/><circle cx="12" cy="7" r="4"/></svg>';

  // ---------- Authentication & Account Modal ----------
  function getUserInitials(displayName, email) {
    const cleaned = String(displayName || '')
      .replace(/\([^)]*\)/g, ' ')
      .trim();
    const parts = cleaned.split(/\s+/).filter(Boolean);
    if (parts.length >= 2) {
      return (parts[0][0] + parts[1][0]).toUpperCase();
    }
    if (parts.length === 1 && parts[0].length >= 2) {
      return parts[0].slice(0, 2).toUpperCase();
    }
    const fallback = (parts[0] || String(email || 'LL').split('@')[0] || 'LL').replace(/[^a-zA-Z0-9]/g, '');
    return (fallback.slice(0, 2) || 'LL').toUpperCase();
  }

  function setAuthError(msg) {
    const el = $('auth-error-msg');
    if (!el) return;
    if (!msg) {
      el.hidden = true;
      el.textContent = '';
      return;
    }
    el.textContent = msg;
    el.hidden = false;
  }

  function setAuthMode(mode) {
    const nextMode = mode === 'register' ? 'register' : 'login';
    state.auth.mode = nextMode;
    const isReg = nextMode === 'register';
    $('auth-tab-login')?.setAttribute('aria-selected', String(!isReg));
    $('auth-tab-register')?.setAttribute('aria-selected', String(isReg));
    if ($('auth-display-name-field')) $('auth-display-name-field').hidden = !isReg;
    if ($('auth-password')) {
      $('auth-password').setAttribute('autocomplete', isReg ? 'new-password' : 'current-password');
    }
    if ($('auth-submit-btn')) {
      $('auth-submit-btn').textContent = isReg ? 'Create Account' : 'Sign In';
    }
    if (!state.auth.authenticated) {
      if ($('auth-modal-title')) {
        $('auth-modal-title').textContent = isReg ? 'Create Your Account' : 'Sign In to LingoLoop';
      }
      if ($('auth-modal-subtitle')) {
        $('auth-modal-subtitle').textContent = isReg
          ? 'Save your language preferences, watch coverage, and vocabulary mastery across sessions.'
          : 'Sync your 3-watch progress, vocabulary mastery, and language preferences across sessions.';
      }
    }
    setAuthError('');
  }

  function renderAuthUI() {
    const { authenticated, user, stats, testAccount } = state.auth;
    const btn = $('open-auth-btn');
    const avatarEl = $('auth-btn-avatar');
    const labelEl = $('auth-btn-label');

    if (authenticated && user) {
      const displayName = user.display_name || user.email || 'Account';
      const initials = getUserInitials(user.display_name, user.email);
      btn?.classList.add('is-signed-in');
      btn?.setAttribute('title', `Signed in as ${displayName} (${user.email || ''})`);
      if (avatarEl) avatarEl.textContent = initials;
      if (labelEl) labelEl.textContent = displayName;
    } else {
      btn?.classList.remove('is-signed-in');
      btn?.setAttribute('title', 'Sign in or create an account');
      if (avatarEl) avatarEl.innerHTML = USER_ICON_SVG;
      if (labelEl) labelEl.textContent = 'Sign In';
    }

    if ($('auth-test-email')) {
      $('auth-test-email').textContent = testAccount?.email || 'test@lingoloop.app';
    }
    if ($('auth-test-password')) {
      $('auth-test-password').textContent = testAccount?.password_hint || 'lingoloop123';
    }

    const signedOutView = $('auth-signed-out-view');
    const signedInView = $('auth-signed-in-view');
    if (authenticated && user) {
      if (signedOutView) signedOutView.hidden = true;
      if (signedInView) signedInView.hidden = false;
      if ($('auth-modal-badge')) $('auth-modal-badge').textContent = 'Signed In';
      if ($('auth-modal-title')) $('auth-modal-title').textContent = 'Your LingoLoop Account';
      if ($('auth-modal-subtitle')) {
        $('auth-modal-subtitle').textContent = 'Your preferences and 3-watch progress are automatically saved to your account.';
      }
      const displayName = user.display_name || user.email || 'Learner';
      if ($('auth-account-avatar')) $('auth-account-avatar').textContent = getUserInitials(user.display_name, user.email);
      if ($('auth-account-name')) $('auth-account-name').textContent = displayName;
      if ($('auth-account-email')) $('auth-account-email').textContent = user.email || '';
      if ($('auth-account-lang-summary')) {
        const p = state.profile;
        if (p) {
          const nativeName = LANG_NAMES[p.native_lang] || p.native_lang;
          const targetName = LANG_NAMES[p.target_lang] || p.target_lang;
          $('auth-account-lang-summary').textContent = `${nativeName} → ${targetName} · ${p.cefr_level}`;
        }
      }
      if ($('auth-stat-started')) $('auth-stat-started').textContent = String(stats?.segments_started ?? 0);
      if ($('auth-stat-completed')) $('auth-stat-completed').textContent = String(stats?.segments_completed ?? 0);
      if ($('auth-stat-mastered')) $('auth-stat-mastered').textContent = String(stats?.words_mastered ?? 0);
    } else {
      if (signedOutView) signedOutView.hidden = false;
      if (signedInView) signedInView.hidden = true;
      if ($('auth-modal-badge')) $('auth-modal-badge').textContent = 'Account';
      setAuthMode(state.auth.mode);
    }
  }

  async function loadAuthMe() {
    try {
      const data = await api('/api/auth/me');
      if (data.test_account) {
        state.auth.testAccount = {
          ...state.auth.testAccount,
          ...data.test_account,
        };
      }
      if (data.authenticated && data.user) {
        state.auth.authenticated = true;
        state.auth.user = data.user;
        state.auth.stats = {
          segments_started: data.stats?.segments_started ?? 0,
          segments_completed: data.stats?.segments_completed ?? 0,
          words_mastered: data.stats?.words_mastered ?? 0,
        };
      } else {
        if (getAuthToken()) setAuthToken('');
        state.auth.authenticated = false;
        state.auth.user = null;
        state.auth.stats = { segments_started: 0, segments_completed: 0, words_mastered: 0 };
      }
      if (data.profile) {
        state.profile = data.profile;
      }
    } catch (err) {
      if (err && err.status === 401) {
        setAuthToken('');
      }
      state.auth.authenticated = false;
      state.auth.user = null;
      state.auth.stats = { segments_started: 0, segments_completed: 0, words_mastered: 0 };
    }
    renderAuthUI();
  }

  function openAuthModal() {
    setAuthError('');
    renderAuthUI();
    const modal = $('auth-modal');
    if (modal) modal.hidden = false;
    if (state.auth.authenticated) {
      loadAuthMe();
    } else {
      $('auth-email')?.focus();
    }
  }

  function closeAuthModal() {
    const modal = $('auth-modal');
    if (modal) modal.hidden = true;
    setAuthError('');
  }

  async function refreshAfterAuthChange() {
    await loadAuthMe();
    await loadProfile();
    await loadDiscover();
    if (state.view === 'lesson' && state.currentVideo?.id) {
      const prevSegIdx = state.currentSegmentIdx;
      await openLesson(state.currentVideo.id);
      if (prevSegIdx > 0 && prevSegIdx < state.currentSegments.length) {
        selectSegment(prevSegIdx);
      }
    }
  }

  async function handleAuthSubmit(e) {
    e.preventDefault();
    setAuthError('');
    const isReg = state.auth.mode === 'register';
    const email = ($('auth-email')?.value || '').trim();
    const password = $('auth-password')?.value || '';
    const displayName = ($('auth-display-name')?.value || '').trim();

    if (!email || !email.includes('@')) {
      setAuthError('Please enter a valid email address.');
      return;
    }
    if (!password || password.length < 6) {
      setAuthError('Password must be at least 6 characters.');
      return;
    }

    const btn = $('auth-submit-btn');
    if (btn) {
      btn.disabled = true;
      btn.textContent = isReg ? 'Creating Account...' : 'Signing In...';
    }
    try {
      const endpoint = isReg ? '/api/auth/register' : '/api/auth/login';
      const payload = isReg ? { email, password, display_name: displayName } : { email, password };
      const res = await api(endpoint, {
        method: 'POST',
        body: JSON.stringify(payload),
      });
      setAuthToken(res.token || '');
      if ($('auth-password')) $('auth-password').value = '';
      closeAuthModal();
      const name = res.user?.display_name || res.user?.email || email;
      showToast(isReg ? `Account created — signed in as ${name}` : `Signed in as ${name}`);
      await refreshAfterAuthChange();
    } catch (err) {
      setAuthError(err.message || 'Authentication failed. Please try again.');
    } finally {
      if (btn) {
        btn.disabled = false;
        btn.textContent = state.auth.mode === 'register' ? 'Create Account' : 'Sign In';
      }
    }
  }

  async function handleDemoLogin() {
    setAuthError('');
    const demoBtn = $('auth-demo-login-btn');
    const email = state.auth.testAccount?.email || 'test@lingoloop.app';
    const password = state.auth.testAccount?.password_hint || 'lingoloop123';
    if (demoBtn) {
      demoBtn.disabled = true;
      demoBtn.textContent = 'Signing in...';
    }
    try {
      const res = await api('/api/auth/login', {
        method: 'POST',
        body: JSON.stringify({ email, password }),
      });
      setAuthToken(res.token || '');
      closeAuthModal();
      const name = res.user?.display_name || state.auth.testAccount?.display_name || email;
      showToast(`Signed in as ${name}`);
      await refreshAfterAuthChange();
    } catch (err) {
      setAuthError(err.message || 'Could not sign in with the test account.');
    } finally {
      if (demoBtn) {
        demoBtn.disabled = false;
        demoBtn.textContent = 'Sign in as Test Account';
      }
    }
  }

  async function handleLogout() {
    const btn = $('auth-logout-btn');
    if (btn) {
      btn.disabled = true;
      btn.textContent = 'Signing out...';
    }
    try {
      await api('/api/auth/logout', { method: 'POST' });
    } catch (_) {
      // Clear local session even if server session was already expired
    } finally {
      setAuthToken('');
      closeAuthModal();
      if (btn) {
        btn.disabled = false;
        btn.textContent = 'Sign Out';
      }
      showToast('Signed out — switched to Guest mode');
      await refreshAfterAuthChange();
    }
  }

  // ---------- Navigation, Ambient Glow & Theme ----------
  function switchView(viewName) {
    const targetView = viewName === 'lesson' ? 'lesson' : viewName === 'explore' ? 'explore' : 'discover';
    stopPlayback();
    if (targetView === 'discover' || targetView === 'explore') {
      state.lastListView = targetView;
    }
    state.view = targetView;
    ['discover', 'explore', 'lesson'].forEach((v) => {
      const sec = $(`view-${v}`);
      if (sec) sec.hidden = v !== targetView;
    });
    document.querySelectorAll('[data-nav]').forEach((el) => {
      const target = el.getAttribute('data-nav');
      if (el.classList.contains('nav-tab')) {
        if (target === targetView) el.setAttribute('aria-current', 'page');
        else el.removeAttribute('aria-current');
      }
    });
    if (targetView === 'explore') {
      syncExploreFilterUI();
      loadDiscover();
    } else if (targetView === 'discover') {
      loadDiscover();
    } else if (targetView === 'lesson') {
      if (!state.currentVideo && state.videos.length > 0) {
        openLesson(state.videos[0].id);
      }
    }
    window.scrollTo(0, 0);
  }

  function initTheme() {
    const saved = localStorage.getItem('lingoloop_theme') || 'dark';
    const isDarkInit = saved !== 'light';
    if (isDarkInit) document.documentElement.classList.add('dark');
    else document.documentElement.classList.remove('dark');
    const toggleBtn = $('theme-toggle-btn');
    if (toggleBtn) {
      toggleBtn.setAttribute('aria-label', isDarkInit ? 'Switch to light mode' : 'Switch to dark mode');
    }
    toggleBtn?.addEventListener('click', () => {
      const isDark = document.documentElement.classList.toggle('dark');
      localStorage.setItem('lingoloop_theme', isDark ? 'dark' : 'light');
      toggleBtn.setAttribute('aria-label', isDark ? 'Switch to light mode' : 'Switch to dark mode');
    });
  }

  function initAmbientGlow() {
    const glow = $('ambient-glow');
    const reduced = window.matchMedia && window.matchMedia('(prefers-reduced-motion: reduce)').matches;
    if (!glow || reduced) return;
    document.addEventListener(
      'pointermove',
      (e) => {
        const xPct = `${((e.clientX / Math.max(1, window.innerWidth)) * 100).toFixed(1)}%`;
        const yPct = `${((e.clientY / Math.max(1, window.innerHeight)) * 100).toFixed(1)}%`;
        glow.style.setProperty('--glow-x', xPct);
        glow.style.setProperty('--glow-y', yPct);
      },
      { passive: true }
    );
  }

  // ---------- Profile, Preferences Modal & Gemini Health ----------
  async function loadProfile() {
    const data = await api('/api/profile');
    state.profile = data.profile;
    renderProfileUI();
    if (!state.profile.onboarding_completed && !sessionStorage.getItem('lingoloop_onb_dismissed')) {
      openOnboardingModal();
    }
  }

  function updateSourceModeLabels() {
    const p = state.profile;
    if (!p) return;
    const nativeName = LANG_NAMES[p.native_lang] || p.native_lang;
    const overrideTarget = $('ingest-target-lang')?.value;
    const effTarget = overrideTarget || p.target_lang;
    const targetName = LANG_NAMES[effTarget] || effTarget;
    const btnTarget = $('source-mode-target');
    const btnNative = $('source-mode-native');
    if (btnTarget) btnTarget.textContent = `${targetName} video (${nativeName} assist)`;
    if (btnNative) btnNative.textContent = `${nativeName} video → Learn ${targetName}`;
  }

  function renderProfileUI() {
    const p = state.profile;
    if (!p) return;
    const nativeName = LANG_NAMES[p.native_lang] || p.native_lang;
    const targetName = LANG_NAMES[p.target_lang] || p.target_lang;
    if ($('header-lang-label')) $('header-lang-label').textContent = `${nativeName} → ${targetName} · ${p.cefr_level}`;
    if ($('setup-native-select')) $('setup-native-select').value = p.native_lang;
    const isTradMandarin = p.target_lang === 'zh-Hant';
    const sidebarTarget = isTradMandarin ? 'zh-Hans' : p.target_lang;
    $('setup-target-menu')?.querySelectorAll('.target-lang-item').forEach((btn) => {
      const code = btn.getAttribute('data-target-lang');
      btn.setAttribute('aria-pressed', String(code === sidebarTarget));
      if (code === 'zh-Hans') {
        const labelSpan = btn.querySelector('span:first-child');
        const tagSpan = btn.querySelector('.target-native-tag');
        if (labelSpan) labelSpan.textContent = isTradMandarin ? 'Mandarin (Trad.)' : 'Mandarin';
        if (tagSpan) tagSpan.textContent = isTradMandarin ? '國語' : '普通话';
      }
    });
    $('setup-cefr-menu')?.querySelectorAll('.cefr-item').forEach((btn) => {
      const match = btn.getAttribute('data-cefr') === p.cefr_level;
      btn.setAttribute('aria-pressed', String(match));
      if (match && $('setup-cefr-desc')) {
        $('setup-cefr-desc').textContent = btn.getAttribute('data-desc') || '';
      }
    });
    $('setup-phonetics-toggle')?.setAttribute('aria-checked', String(p.show_phonetics));
    $('lesson-phonetics-toggle')?.setAttribute('aria-checked', String(p.show_phonetics));
    updateSourceModeLabels();
    syncProfileForms();
    renderAuthUI();
  }

  function renderInterestSelectors(containerId, selectedList) {
    const box = $(containerId);
    if (!box) return;
    const set = new Set(selectedList || []);
    box.innerHTML = INTEREST_OPTIONS.map(
      (opt) => `
      <button type="button" class="chip-btn" data-interest="${opt.id}" aria-pressed="${set.has(opt.id)}">
        ${escapeHtml(opt.label)}
      </button>
    `
    ).join('');
    box.querySelectorAll('.chip-btn').forEach((btn) => {
      btn.addEventListener('click', () => {
        const cur = btn.getAttribute('aria-pressed') === 'true';
        btn.setAttribute('aria-pressed', String(!cur));
      });
    });
  }

  function getSelectedInterests(containerId) {
    const box = $(containerId);
    if (!box) return ['daily'];
    const picked = [];
    box.querySelectorAll('.chip-btn[aria-pressed="true"]').forEach((btn) => {
      picked.push(btn.getAttribute('data-interest'));
    });
    return picked.length ? picked : ['daily'];
  }

  function syncProfileForms() {
    const p = state.profile;
    if (!p) return;
    if ($('onb-native')) $('onb-native').value = p.native_lang;
    if ($('onb-target')) $('onb-target').value = p.target_lang;
    if ($('onb-cefr')) $('onb-cefr').value = p.cefr_level;
    if ($('onb-show-phonetics')) $('onb-show-phonetics').value = String(p.show_phonetics !== false);
    if ($('prof-gemini-key')) $('prof-gemini-key').value = localStorage.getItem('lingoloop_gemini_key') || '';
    renderInterestSelectors('onb-interests-chips', p.interests);
  }

  function openOnboardingModal() {
    syncProfileForms();
    const modal = $('onboarding-modal');
    if (modal) modal.hidden = false;
    checkGeminiHealth();
  }

  function closeOnboardingModal() {
    const modal = $('onboarding-modal');
    if (modal) modal.hidden = true;
    sessionStorage.setItem('lingoloop_onb_dismissed', '1');
  }

  async function saveProfilePayload(payload) {
    const res = await api('/api/profile', {
      method: 'PUT',
      body: JSON.stringify(payload),
    });
    state.profile = res.profile;
    renderProfileUI();
    showToast('Preferences saved');
  }

  async function checkGeminiHealth() {
    const statusEl = $('gemini-status-text');
    if (!statusEl) return;
    const savedKey = (localStorage.getItem('lingoloop_gemini_key') || '').trim();
    statusEl.style.color = 'var(--on-surface-variant)';
    statusEl.textContent = 'Checking Gemini configuration...';
    try {
      const health = await api('/api/health');
      if (savedKey) {
        statusEl.textContent = `Browser API key override saved${health.gemini_env_configured ? ' (server env key also configured)' : ''}. Click "Test Gemini Key" to verify.`;
      } else if (health.gemini_env_configured) {
        statusEl.style.color = 'var(--secondary)';
        statusEl.textContent = 'Server GEMINI_API_KEY is configured. Click "Test Gemini Key" to verify.';
      } else {
        statusEl.textContent = 'No server GEMINI_API_KEY configured — add a key above or lessons will use built-in fallback.';
      }
    } catch (_) {
      statusEl.style.color = 'var(--error)';
      statusEl.textContent = 'Could not check server Gemini health status.';
    }
  }

  async function testGeminiKey() {
    const btn = $('test-gemini-key-btn');
    const statusEl = $('gemini-status-text');
    if (!btn || !statusEl) return;

    const keyVal = ($('prof-gemini-key')?.value || '').trim() || null;
    btn.disabled = true;
    btn.textContent = 'Testing...';
    statusEl.style.color = 'var(--on-surface-variant)';
    statusEl.textContent = 'Testing Gemini connection...';

    try {
      const res = await api('/api/gemini/test', {
        method: 'POST',
        body: JSON.stringify({ gemini_api_key: keyVal }),
      });
      if (res.ok) {
        statusEl.style.color = 'var(--success)';
        const modelTag = res.model ? ` [${res.model}]` : '';
        statusEl.textContent = `✓ ${res.message || 'Gemini connection OK'}${modelTag}`;
      } else {
        statusEl.style.color = 'var(--error)';
        statusEl.textContent = `✕ ${res.message || 'Gemini key test failed.'}`;
      }
    } catch (err) {
      statusEl.style.color = 'var(--error)';
      statusEl.textContent = `✕ ${err.message || 'Failed to test Gemini key.'}`;
    } finally {
      btn.disabled = false;
      btn.textContent = 'Test Gemini Key';
    }
  }

  // ---------- Discover & Video Ingestion ----------
  async function loadDiscover() {
    const q = state.activeFilter !== 'all' ? `?category=${encodeURIComponent(state.activeFilter)}` : '';
    const data = await api(`/api/discover${q}`);
    state.videos = data.videos || [];
    renderVideoGrid();
  }

  function syncExploreFilterUI() {
    $('explore-lang-menu')?.querySelectorAll('[data-explore-lang]').forEach((btn) => {
      btn.setAttribute('aria-pressed', String(btn.getAttribute('data-explore-lang') === state.exploreLang));
    });
    $('explore-cefr-menu')?.querySelectorAll('[data-explore-cefr]').forEach((btn) => {
      btn.setAttribute('aria-pressed', String(btn.getAttribute('data-explore-cefr') === state.exploreCefr));
    });
    if ($('explore-cefr-reset')) {
      $('explore-cefr-reset').textContent = state.exploreCefr === 'all' ? 'All Levels' : `${state.exploreCefr} · Clear`;
    }
    $('interest-filter-row')?.querySelectorAll('.chip-btn').forEach((chip) => {
      chip.setAttribute('aria-pressed', String(chip.getAttribute('data-filter') === state.activeFilter));
    });
  }

  function getFilteredExploreVideos() {
    return state.videos.filter((v) => {
      if (state.exploreLang !== 'all') {
        const matchLang =
          v.target_lang === state.exploreLang ||
          (state.exploreLang === 'zh-Hans' && v.target_lang === 'zh-Hant');
        if (!matchLang) return false;
      }
      if (state.exploreCefr !== 'all' && v.cefr_level !== state.exploreCefr) {
        return false;
      }
      return true;
    });
  }

  function resetExploreFilters() {
    state.activeFilter = 'all';
    state.exploreLang = 'all';
    state.exploreCefr = 'all';
    syncExploreFilterUI();
    loadDiscover();
  }

  function renderVideoGrid() {
    const grid = $('video-grid');
    if (!grid) return;
    const filteredVideos = getFilteredExploreVideos();
    if ($('explore-results-count')) {
      $('explore-results-count').textContent = `${filteredVideos.length} ${filteredVideos.length === 1 ? 'lesson' : 'lessons'}`;
    }
    if (!filteredVideos.length) {
      const hasFilters = state.activeFilter !== 'all' || state.exploreLang !== 'all' || state.exploreCefr !== 'all';
      grid.innerHTML = `<div class="rail-panel" style="grid-column: 1 / -1; text-align: center; padding: 36px; align-items: center;">
        <p style="margin: 0; font-size: 15px; color: var(--on-surface-variant);">No curated lessons match those filters yet. ${hasFilters ? 'Try resetting your sidebar filters or paste a YouTube link on Discover.' : 'Paste any YouTube link on Discover to generate one!'}</p>
        ${hasFilters ? '<button type="button" id="explore-clear-filters-btn" class="btn-secondary" style="margin-top: 8px;">Reset Filters</button>' : ''}
      </div>`;
      $('explore-clear-filters-btn')?.addEventListener('click', resetExploreFilters);
      return;
    }

    const userInterests = new Set(state.profile?.interests || []);
    const interestLabels = Object.fromEntries(INTEREST_OPTIONS.map((o) => [o.id, o.label]));
    grid.innerHTML = filteredVideos
      .map((v) => {
        const dur = fmtSec(v.duration_sec);
        const segLabel = `${v.segment_count} ${v.segment_count === 1 ? 'segment' : 'segments'}`;
        const langName = LANG_NAMES[v.target_lang] || v.target_lang;
        const srcName = LANG_NAMES[v.source_lang] || v.source_lang;
        const langTag =
          v.source_lang && v.source_lang !== v.target_lang
            ? `${srcName} → ${langName} · ${v.cefr_level}`
            : `${langName} · ${v.cefr_level}`;
        const catLabel = interestLabels[v.category] || v.category || '';
        const interestMatch = userInterests.has(v.category) ? ' · Matches interest' : '';
        const statusBadge = v.completed_any
          ? `<span class="mono-badge" style="background: var(--success-container); color: var(--success);">Practiced</span>`
          : `<span class="card-vocab-tag">${v.vocab_count} target words</span>`;
        return `
        <button type="button" class="video-card" data-video-id="${escapeHtml(v.id)}">
          <div class="thumb-wrap">
            <img src="${escapeHtml(v.thumbnail_url)}" alt="${escapeHtml(v.title)}" onerror="this.src='/static/thumbs/taipei_coffee.jpg'" />
            <span class="thumb-duration">${dur} · ${segLabel}</span>
          </div>
          <div class="card-meta-row">
            <span class="card-lang-tag">${escapeHtml(langTag)}</span>
            ${statusBadge}
          </div>
          <h2 class="card-title">${escapeHtml(v.title)}</h2>
          <p class="card-channel">${escapeHtml(v.channel_name)}${catLabel ? ` · ${escapeHtml(catLabel)}` : ''}${interestMatch}</p>
        </button>`;
      })
      .join('');

    grid.querySelectorAll('.video-card').forEach((card) => {
      card.addEventListener('click', () => {
        const vid = card.getAttribute('data-video-id');
        openLesson(vid);
      });
    });
  }

  function setIngestStatus(msg, variant = '') {
    const banner = $('ingest-status-banner');
    if (!banner) return;
    banner.classList.remove('is-success', 'is-warning', 'is-error');
    if (!msg) {
      banner.hidden = true;
      banner.textContent = '';
      return;
    }
    if (variant) banner.classList.add(variant);
    banner.textContent = msg;
    banner.hidden = false;
  }

  function formatIngestFeedback(res) {
    const segCount = res.segment_count || 1;
    const segNote = `${segCount} segment${segCount > 1 ? 's' : ''}`;
    const langTag = res.caption_lang ? ` (${res.caption_lang})` : '';
    const errSnippet = res.ai_error ? String(res.ai_error).slice(0, 120) : '';

    let sourceNote = '';
    if (res.caption_source === 'youtube_captions') {
      sourceNote = `Live YouTube captions${langTag} transcribed`;
    } else if (res.caption_source === 'youtube_asr') {
      sourceNote = `Live YouTube auto-captions (ASR)${langTag} transcribed`;
    } else if (res.caption_source === 'user_transcript') {
      sourceNote = 'Custom transcript parsed';
    } else if (res.caption_source === 'demo_fallback') {
      sourceNote = 'YouTube captions unavailable — fallback study script loaded';
    } else if (res.caption_source === 'cached' || res.ai_mode === 'cached') {
      return {
        message: 'Loaded cached lesson (enable Re-translate in Advanced options to refresh with Gemini).',
        variant: 'is-warning',
      };
    } else {
      sourceNote = `Lesson prepared (${segNote})`;
    }

    if (res.ai_mode === 'gemini') {
      return {
        message: `${sourceNote} · Gemini translation & vocabulary succeeded (${segNote}).`,
        variant: 'is-success',
      };
    }
    if (res.ai_error) {
      return {
        message: `${sourceNote} · Gemini fell back (${errSnippet}) — built-in fallback used.`,
        variant: 'is-warning',
      };
    }
    return {
      message: `${sourceNote} · Built-in fallback translation used (${segNote}). Add a Gemini key in Preferences for AI translation.`,
      variant: 'is-warning',
    };
  }

  async function handleIngestSubmit(e) {
    e.preventDefault();
    const urlInput = $('youtube-url-input');
    const url = (urlInput?.value || '').trim();
    if (!url) return;

    const startVal = $('ingest-start-sec')?.value || '';
    const endVal = $('ingest-end-sec')?.value || '';
    if (startVal !== '' && endVal !== '' && Number(endVal) <= Number(startVal)) {
      const msg = 'Custom End (sec) must be greater than Custom Start (sec).';
      setIngestStatus(msg, 'is-error');
      showToast(msg);
      return;
    }

    const btn = $('start-lesson-btn');
    if (btn) {
      btn.disabled = true;
      btn.textContent = 'Preparing...';
    }
    setIngestStatus('Fetching video transcript & preparing 3-watch lesson...', '');

    try {
      const payload = {
        youtube_url: url,
        source_lang: state.sourceMode || 'target',
        target_lang: $('ingest-target-lang')?.value || null,
        category: $('ingest-category')?.value || 'daily',
        transcript_text: $('ingest-transcript-input')?.value || null,
        custom_start_sec: startVal !== '' ? Number(startVal) : null,
        custom_end_sec: endVal !== '' ? Number(endVal) : null,
        gemini_api_key: (localStorage.getItem('lingoloop_gemini_key') || '').trim() || null,
        force_refresh: Boolean($('ingest-force-refresh')?.checked),
      };
      const res = await api('/api/videos/ingest', {
        method: 'POST',
        body: JSON.stringify(payload),
      });
      if (urlInput) urlInput.value = '';
      const feedback = formatIngestFeedback(res);
      setIngestStatus(feedback.message, feedback.variant);
      showToast(feedback.message, 5200);
      await openLesson(res.video_id);
    } catch (err) {
      setIngestStatus(err.message, 'is-error');
      showToast(err.message);
    } finally {
      if (btn) {
        btn.disabled = false;
        btn.textContent = 'Start Lesson';
      }
    }
  }

  // ---------- 3-Watch Lesson Player ----------
  async function openLesson(videoId) {
    try {
      const data = await api(`/api/videos/${encodeURIComponent(videoId)}`);
      state.currentVideo = data.video;
      state.currentSegments = data.segments || [];
      state.currentSegmentIdx = 0;
      state.exercises = null;
      switchView('lesson');
      selectSegment(0);
    } catch (err) {
      showToast(err.message);
    }
  }

  function currentSeg() {
    return state.currentSegments[state.currentSegmentIdx] || null;
  }

  function syncYtModeButton() {
    const btn = $('toggle-yt-mode-btn');
    if (!btn) return;
    btn.setAttribute('aria-pressed', String(state.useYoutubeEmbed));
    btn.textContent = state.useYoutubeEmbed ? 'Use Synced Study Player' : 'Use Live YouTube Embed';
  }

  function selectSegment(idx) {
    stopPlayback();
    state.currentSegmentIdx = idx;
    state.activeVocabId = null;
    const seg = currentSeg();
    if (!seg) return;

    if (seg.practice_unlocked && seg.session3_done) {
      state.watchStage = 4;
    } else if (seg.practice_unlocked) {
      state.watchStage = 4;
    } else if (seg.watch3_unlocked) {
      state.watchStage = 3;
    } else if (seg.watch2_unlocked) {
      state.watchStage = 2;
    } else {
      state.watchStage = 1;
    }
    if (seg.watch1_pct < 90) state.watchStage = 1;

    state.currentTimeSec = seg.start_sec;
    state.lastSpokenLineIdx = -1;
    state.pendingBuckets.clear();
    state.exercises = null;

    renderLessonHeader();
    renderSegmentRail();
    renderLessonStage();
    syncYtModeButton();
    if (state.useYoutubeEmbed) {
      mountYouTubePlayer();
    }
  }

  function renderLessonHeader() {
    const v = state.currentVideo;
    if (!v) return;
    const langName = LANG_NAMES[v.target_lang] || v.target_lang;
    const srcName = LANG_NAMES[v.source_lang] || v.source_lang;
    if ($('lesson-lang-cefr')) {
      $('lesson-lang-cefr').textContent =
        v.source_lang && v.source_lang !== v.target_lang
          ? `${srcName} video → Learning ${langName} · ${v.cefr_level}`
          : `${langName} · ${v.cefr_level}`;
    }
    const captionLabels = {
      youtube_captions: 'YouTube Captions',
      youtube_asr: 'YouTube ASR',
      user_transcript: 'Custom Transcript',
      demo_fallback: 'Study Script Fallback',
    };
    const capLabel = v.caption_source && captionLabels[v.caption_source]
      ? `${captionLabels[v.caption_source]}${v.caption_lang ? ` (${v.caption_lang})` : ''}`
      : '';
    if ($('lesson-channel')) {
      $('lesson-channel').textContent = capLabel ? `${v.channel_name} · ${capLabel}` : v.channel_name;
    }
    if ($('lesson-title')) $('lesson-title').textContent = v.title;
    if ($('lesson-duration-pill')) {
      $('lesson-duration-pill').textContent = `${fmtSec(v.duration_sec)} total · ${state.currentSegments.length} ${state.currentSegments.length === 1 ? 'segment' : 'segments'}`;
    }

    const visual = $('study-player-visual');
    if (visual) visual.style.backgroundImage = `url('${v.thumbnail_url}')`;

    const isChinese = ['zh-Hans', 'zh-Hant', 'yue'].includes(v.target_lang);
    if ($('lesson-phonetic-wrap')) $('lesson-phonetic-wrap').hidden = !isChinese;
  }

  function renderSegmentRail() {
    const segs = state.currentSegments;
    if ($('rail-segment-count')) {
      $('rail-segment-count').textContent = `${segs.length} ${segs.length === 1 ? 'part' : 'parts'}`;
    }
    const list = $('segment-selector-list');
    if (!list) return;
    list.innerHTML = segs
      .map((s, idx) => {
        const active = idx === state.currentSegmentIdx;
        const badge = s.session3_done ? '✓' : `${fmtSec(s.start_sec)}–${fmtSec(s.end_sec)}`;
        return `<button type="button" class="segment-btn ${active ? 'is-selected' : ''}" data-seg-idx="${idx}" aria-pressed="${active}">
          <span>${escapeHtml(s.title)}</span>
          <span style="font-family: var(--font-mono); font-size: 11px; white-space: nowrap; flex-shrink: 0;">${badge}</span>
        </button>`;
      })
      .join('');
    list.querySelectorAll('.segment-btn').forEach((btn) => {
      btn.addEventListener('click', () => selectSegment(Number(btn.getAttribute('data-seg-idx'))));
    });
  }

  function renderLessonStage() {
    const seg = currentSeg();
    if (!seg) return;

    const steps = [
      { n: 1, unlocked: true, pct: seg.watch1_pct, done: seg.watch1_pct >= 90 },
      { n: 2, unlocked: seg.watch2_unlocked, pct: seg.watch2_pct, done: seg.watch2_pct >= 90 },
      { n: 3, unlocked: seg.watch3_unlocked, pct: seg.watch3_pct, done: seg.watch3_pct >= 90 },
      { n: 4, unlocked: seg.practice_unlocked, pct: seg.session3_done ? 100 : 0, done: Boolean(seg.session3_done) },
    ];

    steps.forEach((st) => {
      const btn = $(`step-btn-${st.n}`);
      const sub = $(`step-sub-${st.n}`);
      if (!btn || !sub) return;
      const badge = btn.querySelector('.step-badge');
      btn.classList.remove('is-active', 'is-locked', 'is-done');
      if (!st.unlocked) {
        btn.classList.add('is-locked');
        if (badge) badge.innerHTML = LOCK_ICON_SVG;
        sub.textContent = 'Locked';
      } else if (st.n === state.watchStage) {
        btn.classList.add('is-active');
        if (badge) badge.innerHTML = st.done ? CHECK_ICON_SVG : String(st.n);
        sub.textContent = st.n === 4 ? (st.done ? 'Completed' : 'Ready') : `${Math.round(st.pct)}% / 90%`;
      } else if (st.done) {
        btn.classList.add('is-done');
        if (badge) badge.innerHTML = CHECK_ICON_SVG;
        sub.textContent = 'Completed';
      } else {
        if (badge) badge.textContent = String(st.n);
        sub.textContent = st.n === 4 ? 'Ready' : `${Math.round(st.pct)}% / 90%`;
      }
    });

    const inPractice = state.watchStage === 4;
    if ($('watch-stage-panel')) $('watch-stage-panel').hidden = inPractice;
    if ($('practice-arena-panel')) $('practice-arena-panel').hidden = !inPractice;

    if (inPractice) {
      if ($('player-stage-pill')) $('player-stage-pill').textContent = 'Step 4 · 3 Practice Sessions';
      loadExercisesForSegment();
    } else {
      const stageNames = {
        1: 'Watch 1 · Translated Context',
        2: 'Watch 2 · Target Subtitles',
        3: 'Watch 3 · Pure Listening (No Subtitles)',
      };
      if ($('player-stage-pill')) $('player-stage-pill').textContent = stageNames[state.watchStage] || '';
      renderActiveSubtitle();
      renderCoverageMeter();
    }

    renderTranscriptRail();
    renderVocabRail();
  }

  function getActiveLine() {
    const seg = currentSeg();
    if (!seg || !seg.lines || !seg.lines.length) return null;
    const t = state.currentTimeSec;
    if (t < seg.lines[0].start_sec) return seg.lines[0];
    const found = seg.lines.find((ln) => t >= ln.start_sec && t < ln.end_sec);
    return found || seg.lines[seg.lines.length - 1];
  }

  function renderActiveSubtitle() {
    const seg = currentSeg();
    if (!seg) return;
    const line = getActiveLine();
    const stage = state.watchStage;
    const showPhon = state.profile?.show_phonetics !== false;

    const stageBox = $('subtitle-stage');
    if (stageBox) {
      stageBox.classList.toggle('pinyin-hidden', !showPhon);
    }

    const mainEl = $('stage-main-line');
    const phonEl = $('stage-phonetic-line');
    const helpEl = $('stage-helper-text');
    const overlayEl = $('video-overlay-caption');

    const rel = Math.max(0, state.currentTimeSec - seg.start_sec);
    const total = Math.max(1, seg.end_sec - seg.start_sec);
    const pct = Math.min(100, (rel / total) * 100);
    if ($('player-time-readout')) $('player-time-readout').textContent = `${fmtSec(rel)} / ${fmtSec(total)}`;
    if ($('player-scrubber-fill')) $('player-scrubber-fill').style.width = `${pct}%`;
    if ($('player-scrubber-track')) $('player-scrubber-track').setAttribute('aria-valuenow', String(Math.round(pct)));

    if (stage === 1) {
      if (phonEl) {
        phonEl.hidden = true;
        phonEl.textContent = '';
      }
      if (mainEl) mainEl.textContent = line ? line.translated_text : 'Press Play to begin Watch 1.';
      if (helpEl) helpEl.textContent = 'Watch 1: Translated subtitles only — focus on understanding the context and story (≥ 90% unlocks Watch 2).';
      if (overlayEl) overlayEl.textContent = line ? line.translated_text : '';
    } else if (stage === 2) {
      const targetLang = state.currentVideo?.target_lang || '';
      const isChinese = ['zh-Hans', 'zh-Hant', 'yue'].includes(targetLang);
      const rubyHtml =
        line && isChinese && showPhon && line.phonetic_text
          ? buildRubySubtitleHtml(line.target_text, line.phonetic_text, targetLang)
          : null;

      if (rubyHtml) {
        if (phonEl) {
          phonEl.hidden = true;
          phonEl.textContent = '';
        }
        if (mainEl) mainEl.innerHTML = rubyHtml;
      } else {
        if (line && showPhon && line.phonetic_text) {
          if (phonEl) {
            phonEl.hidden = false;
            phonEl.textContent = line.phonetic_text;
          }
        } else if (phonEl) {
          phonEl.hidden = true;
          phonEl.textContent = '';
        }
        if (mainEl) mainEl.textContent = line ? line.target_text : '';
      }

      if (helpEl) helpEl.textContent = 'Watch 2: Target language subtitles only — connect spoken sounds to words (≥ 90% unlocks Watch 3).';
      if (overlayEl) overlayEl.textContent = line ? line.target_text : '';
    } else {
      if (phonEl) {
        phonEl.hidden = true;
        phonEl.textContent = '';
      }
      if (mainEl) mainEl.textContent = '🎧 Pure Listening — All Subtitles Hidden';
      if (helpEl) helpEl.textContent = 'Watch 3: Listen without subtitles to train ear comprehension (≥ 90% unlocks 3 Practice Sessions).';
      if (overlayEl) overlayEl.textContent = '';
    }
  }

  function renderCoverageMeter() {
    const seg = currentSeg();
    if (!seg || state.watchStage === 4) return;
    const pct = Number(seg[`watch${state.watchStage}_pct`] || 0);
    if ($('coverage-label')) $('coverage-label').textContent = `Watch ${state.watchStage} Coverage Progress`;
    if ($('coverage-pct-text')) $('coverage-pct-text').textContent = `${Math.round(pct)}% / 90% required`;
    const fill = $('coverage-fill');
    if (fill) {
      fill.style.width = `${Math.min(100, pct)}%`;
      fill.classList.toggle('is-complete', pct >= 90);
    }
  }

  function renderTranscriptRail() {
    const seg = currentSeg();
    if (!seg) return;
    const list = $('rail-transcript-list');
    const badge = $('rail-transcript-mode');
    if (!list || !badge) return;

    if (state.watchStage === 3) {
      badge.textContent = 'Hidden';
      list.innerHTML = `<div class="vocab-preview-item" style="text-align: center; padding: 18px;">
        <span style="font-size: 13px; color: var(--on-surface-variant);">Transcript hidden during Watch 3 (Pure Listening)</span>
      </div>`;
      return;
    }

    badge.textContent = state.watchStage === 1 ? 'Translated' : 'Target';
    const activeLine = getActiveLine();
    const showPhon = state.profile?.show_phonetics !== false;

    list.innerHTML = seg.lines
      .map((ln) => {
        const isCurrent = Boolean(activeLine && activeLine.id === ln.id);
        const text = state.watchStage === 1 ? ln.translated_text : ln.target_text;
        const phon =
          state.watchStage === 2 && showPhon && ln.phonetic_text
            ? `<span style="font-family: var(--font-mono); font-size: 11px; color: var(--secondary);">${escapeHtml(ln.phonetic_text)}</span>`
            : '';
        return `<button type="button" class="transcript-line-btn ${isCurrent ? 'is-current' : ''}" data-seek="${ln.start_sec}"${isCurrent ? ' aria-current="true"' : ''}>
          <span style="font-family: var(--font-mono); font-size: 11px; color: var(--on-surface-variant);">${fmtSec(ln.start_sec)}</span>
          ${phon}
          <span style="font-size: 13px; font-weight: 500;">${escapeHtml(text)}</span>
        </button>`;
      })
      .join('');

    list.querySelectorAll('.transcript-line-btn').forEach((btn) => {
      btn.addEventListener('click', () => seekTo(Number(btn.getAttribute('data-seek'))));
    });
  }

  function renderVocabRail() {
    const seg = currentSeg();
    if (!seg) return;
    if ($('rail-vocab-cefr')) {
      $('rail-vocab-cefr').textContent = `${state.currentVideo?.cefr_level || 'B1'} · ${seg.vocab.length}`;
    }
    const list = $('rail-vocab-list');
    if (!list) return;
    const showPhon = state.profile?.show_phonetics !== false;
    list.innerHTML = seg.vocab
      .map((v) => {
        const clipStart = Number(v.clip_start_sec ?? seg.start_sec ?? 0);
        const isActive = state.activeVocabId === v.id;
        return `
      <button type="button" class="vocab-preview-item vocab-item-btn ${isActive ? 'is-active' : ''}" data-vocab-id="${escapeHtml(v.id)}" data-word="${escapeHtml(v.word)}" data-clip-start="${clipStart}" aria-pressed="${isActive}" title="Pronounce word &amp; seek to ${fmtSec(clipStart)}">
        <div style="display: flex; justify-content: space-between; align-items: baseline; gap: 6px;">
          <strong style="font-size: 14px;">${escapeHtml(v.word)}</strong>
          <span class="mono-badge">${escapeHtml(v.cefr_level)} · ${escapeHtml(v.part_of_speech)}</span>
        </div>
        ${showPhon && v.phonetic ? `<span style="font-family: var(--font-mono); font-size: 12px; color: var(--secondary);">${escapeHtml(v.phonetic)}</span>` : ''}
        <div style="display: flex; justify-content: space-between; align-items: baseline; gap: 8px;">
          <span style="font-size: 12px; color: var(--on-surface-variant);">${escapeHtml(v.translation)}</span>
          <span style="font-family: var(--font-mono); font-size: 11px; color: var(--secondary); white-space: nowrap;">🔊 ${fmtSec(clipStart)}</span>
        </div>
      </button>
    `;
      })
      .join('');

    list.querySelectorAll('.vocab-item-btn').forEach((btn) => {
      btn.addEventListener('click', () => {
        const vocabId = btn.getAttribute('data-vocab-id');
        const word = btn.getAttribute('data-word') || '';
        const clipStart = Number(btn.getAttribute('data-clip-start') || 0);
        state.activeVocabId = vocabId;
        list.querySelectorAll('.vocab-item-btn').forEach((b) => {
          const active = b === btn;
          b.classList.toggle('is-active', active);
          b.setAttribute('aria-pressed', String(active));
        });
        speakText(word, state.currentVideo?.target_lang || 'en', state.speed);
        seekTo(clipStart);
      });
    });
  }

  // ---------- Playback Engine (Synced Study Player + Optional Live YouTube IFrame) ----------
  function togglePlayback() {
    if (state.isPlaying) {
      stopPlayback();
    } else {
      startPlayback();
    }
  }

  function startPlayback() {
    const seg = currentSeg();
    if (!seg) return;
    if (state.watchStage === 4) {
      showToast('Switch to Watch 1–3 above to replay the video segment.');
      return;
    }
    if (state.currentTimeSec >= seg.end_sec - 0.5) {
      state.currentTimeSec = seg.start_sec;
    }
    state.isPlaying = true;
    if ($('player-play-btn')) $('player-play-btn').textContent = '❚❚ Pause';

    if (state.useYoutubeEmbed && state.ytPlayer && typeof state.ytPlayer.playVideo === 'function') {
      try {
        state.ytPlayer.setPlaybackRate(state.speed);
        state.ytPlayer.seekTo(state.currentTimeSec, true);
        state.ytPlayer.playVideo();
      } catch (_) {}
    } else {
      const line = getActiveLine();
      if (line) {
        state.lastSpokenLineIdx = line.line_index;
        speakText(line.target_text, state.currentVideo?.target_lang || 'en', state.speed);
      }
    }

    clearInterval(state.playTimer);
    state.playTimer = setInterval(onPlaybackTick, 500);
    clearInterval(state.syncTimer);
    state.syncTimer = setInterval(flushProgressBuckets, 2000);
  }

  function stopPlayback() {
    state.isPlaying = false;
    const btn = $('player-play-btn');
    if (btn) btn.textContent = '▶ Play';
    clearInterval(state.playTimer);
    clearInterval(state.syncTimer);
    if (state.ytPlayer && typeof state.ytPlayer.pauseVideo === 'function') {
      try {
        state.ytPlayer.pauseVideo();
      } catch (_) {}
    }
    if ('speechSynthesis' in window) {
      try {
        window.speechSynthesis.cancel();
      } catch (_) {}
    }
    flushProgressBuckets();
  }

  function seekTo(sec) {
    const seg = currentSeg();
    if (!seg) return;
    state.currentTimeSec = Math.max(seg.start_sec, Math.min(seg.end_sec, sec));
    state.lastSpokenLineIdx = -1;
    if (state.useYoutubeEmbed && state.ytPlayer && typeof state.ytPlayer.seekTo === 'function') {
      try {
        state.ytPlayer.seekTo(state.currentTimeSec, true);
      } catch (_) {}
    }
    renderActiveSubtitle();
    renderTranscriptRail();
  }

  async function onPlaybackTick() {
    const seg = currentSeg();
    if (!seg || !state.isPlaying) return;

    if (state.useYoutubeEmbed && state.ytPlayer && typeof state.ytPlayer.getCurrentTime === 'function') {
      try {
        const ytTime = state.ytPlayer.getCurrentTime();
        if (typeof ytTime === 'number' && !Number.isNaN(ytTime)) {
          state.currentTimeSec = ytTime;
        }
      } catch (_) {}
    } else {
      state.currentTimeSec += 0.5 * state.speed;
      const line = getActiveLine();
      if (line && line.line_index !== state.lastSpokenLineIdx) {
        state.lastSpokenLineIdx = line.line_index;
        speakText(line.target_text, state.currentVideo?.target_lang || 'en', state.speed);
      }
    }

    const bucket = Math.floor(state.currentTimeSec);
    if (bucket >= seg.start_sec && bucket < seg.end_sec) {
      state.pendingBuckets.add(bucket);
    }

    renderActiveSubtitle();
    renderTranscriptRail();

    if (state.currentTimeSec >= seg.end_sec) {
      state.currentTimeSec = seg.end_sec;
      await flushProgressBuckets();
      stopPlayback();
    }
  }

  async function flushProgressBuckets() {
    const seg = currentSeg();
    if (!seg || state.watchStage === 4 || state.pendingBuckets.size === 0) return;
    const buckets = Array.from(state.pendingBuckets);
    state.pendingBuckets.clear();
    const stage = state.watchStage;
    const prevUnlocked2 = seg.watch2_unlocked;
    const prevUnlocked3 = seg.watch3_unlocked;
    const prevPractice = seg.practice_unlocked;

    try {
      const res = await api(`/api/segments/${encodeURIComponent(seg.id)}/progress`, {
        method: 'POST',
        body: JSON.stringify({ stage, buckets }),
      });
      state.currentSegments[state.currentSegmentIdx] = res.segment;
      const updated = res.segment;
      renderLessonStage();

      if (!prevUnlocked2 && updated.watch2_unlocked) {
        showToast('Watch 1 complete (≥90%)! Watch 2: Target Subtitles unlocked.');
      } else if (!prevUnlocked3 && updated.watch3_unlocked) {
        showToast('Watch 2 complete (≥90%)! Watch 3: Pure Listening unlocked.');
      } else if (!prevPractice && updated.practice_unlocked) {
        showToast('All 3 watches complete! 3 Practice Sessions unlocked.');
      }
    } catch (_) {}
  }

  function mountYouTubePlayer() {
    const v = state.currentVideo;
    const seg = currentSeg();
    const mount = $('yt-player-mount');
    const visual = $('study-player-visual');
    if (!v || !seg || !mount || !visual) return;
    mount.hidden = false;
    visual.hidden = true;
    syncYtModeButton();

    const loadPlayer = () => {
      if (state.ytPlayer && typeof state.ytPlayer.destroy === 'function') {
        try {
          state.ytPlayer.destroy();
        } catch (_) {}
      }
      mount.innerHTML = '<div id="yt-iframe-inner"></div>';
      state.ytPlayer = new window.YT.Player('yt-iframe-inner', {
        videoId: v.youtube_id,
        playerVars: {
          start: seg.start_sec,
          end: seg.end_sec,
          cc_load_policy: 0,
          rel: 0,
          modestbranding: 1,
        },
        events: {
          onError: () => {
            showToast('YouTube embed blocked or unavailable — switched to Synced Study Player.');
            state.useYoutubeEmbed = false;
            mount.hidden = true;
            visual.hidden = false;
            syncYtModeButton();
          },
        },
      });
    };

    if (window.YT && window.YT.Player) {
      loadPlayer();
    } else {
      const tag = document.createElement('script');
      tag.src = 'https://www.youtube.com/iframe_api';
      tag.onerror = () => {
        showToast('YouTube IFrame API unreachable — using Synced Study Player.');
        state.useYoutubeEmbed = false;
        mount.hidden = true;
        visual.hidden = false;
        syncYtModeButton();
      };
      window.onYouTubeIframeAPIReady = () => {
        state.ytApiReady = true;
        if (state.useYoutubeEmbed) loadPlayer();
      };
      document.head.appendChild(tag);
    }
  }

  // ---------- 3-Session Exercise Arena ----------
  async function loadExercisesForSegment() {
    const seg = currentSeg();
    if (!seg || !seg.practice_unlocked) return;
    try {
      const data = await api(`/api/exercises/${encodeURIComponent(seg.id)}`);
      state.exercises = data.sessions;
      if ($('practice-vocab-count')) $('practice-vocab-count').textContent = `${seg.vocab.length} words`;

      if ($('tab-session-2')) {
        $('tab-session-2').disabled = !seg.session1_done;
        $('tab-session-2').textContent = seg.session1_done ? '2. Audio Cloze' : '2. Audio Cloze 🔒';
      }
      if ($('tab-session-3')) {
        $('tab-session-3').disabled = !seg.session2_done;
        $('tab-session-3').textContent = seg.session2_done ? '3. Active Recall' : '3. Active Recall 🔒';
      }

      if (!seg.session1_done) state.activeSession = 1;
      else if (!seg.session2_done) state.activeSession = 2;
      else state.activeSession = 3;

      state.questionIdx = 0;
      state.sessionScore = 0;
      state.questionAnswered = false;
      renderExerciseQuestion();
    } catch (err) {
      showToast(err.message);
    }
  }

  function renderExerciseQuestion() {
    const seg = currentSeg();
    const sessObj = state.exercises?.[String(state.activeSession)];
    const body = $('exercise-question-body');
    if (!seg || !sessObj || !body) return;

    [1, 2, 3].forEach((n) => {
      $(`tab-session-${n}`)?.setAttribute('aria-selected', String(n === state.activeSession));
    });

    const qs = sessObj.questions || [];
    if (state.questionIdx >= qs.length) {
      const isFinalSession = state.activeSession === 3;
      const vocabCount = seg.vocab ? seg.vocab.length : qs.length;
      body.innerHTML = `
        <div class="session-summary-card" style="padding: 20px; border-radius: var(--radius-md); background: var(--success-container); color: var(--success); text-align: center;">
          <p style="margin: 0; font-size: 17px; font-weight: 600;">${isFinalSession ? 'All 3 Practice Sessions Complete!' : `${escapeHtml(sessObj.title)} Complete!`}</p>
          <p style="margin: 6px 0 0; font-family: var(--font-mono); font-size: 13px;">Score: ${state.sessionScore} / ${qs.length}${isFinalSession ? ` · ${vocabCount} target words mastered` : ''}</p>
          ${isFinalSession ? `<p style="margin: 8px 0 0; font-size: 13px; color: var(--on-surface-variant);">Great work completing all 3 watches and sequential practice sessions for this segment.</p>` : ''}
        </div>
        <div style="display: flex; justify-content: flex-end; gap: 10px; flex-wrap: wrap;">
          <button type="button" id="restart-session-btn" class="btn-secondary">Retry Session</button>
          ${
            state.activeSession < 3
              ? `<button type="button" id="next-session-btn" class="btn-primary">Continue to Session ${state.activeSession + 1} →</button>`
              : `<button type="button" id="back-to-explore-complete-btn" class="btn-secondary">Explore More Lessons</button><button type="button" id="back-to-discover-complete-btn" class="btn-primary">Back to Discover</button>`
          }
        </div>
      `;
      $('restart-session-btn')?.addEventListener('click', () => {
        state.questionIdx = 0;
        state.sessionScore = 0;
        state.questionAnswered = false;
        renderExerciseQuestion();
      });
      $('next-session-btn')?.addEventListener('click', () => {
        state.activeSession += 1;
        state.questionIdx = 0;
        state.sessionScore = 0;
        state.questionAnswered = false;
        renderExerciseQuestion();
      });
      $('back-to-explore-complete-btn')?.addEventListener('click', () => switchView('explore'));
      $('back-to-discover-complete-btn')?.addEventListener('click', () => switchView('discover'));
      return;
    }

    const q = qs[state.questionIdx];
    const progressTag = `<span style="font-family: var(--font-mono); font-size: 12px; color: var(--on-surface-variant);">${state.questionIdx + 1} / ${qs.length}</span>`;

    if (state.activeSession === 1) {
      body.innerHTML = `
        <div style="display: flex; justify-content: space-between; align-items: center;">
          <span class="mono-badge">${escapeHtml(sessObj.title)}</span>
          ${progressTag}
        </div>
        <div>
          <p style="margin: 0; font-size: 24px; font-weight: 600;">${escapeHtml(q.word)}
            ${q.phonetic ? `<span style="font-family: var(--font-mono); font-size: 14px; color: var(--secondary); margin-left: 8px;">${escapeHtml(q.phonetic)}</span>` : ''}
          </p>
          <p style="margin: 6px 0 0; font-size: 13px; color: var(--on-surface-variant);">Context: "${escapeHtml(q.context_sentence)}"</p>
        </div>
        <div style="display: grid; gap: 8px;" id="ex-choices">
          ${q.choices.map((c) => `<button type="button" class="choice-btn" data-choice="${escapeHtml(c)}">${escapeHtml(c)}</button>`).join('')}
        </div>
        <div id="ex-feedback" hidden style="font-size: 13px; padding: 10px 12px; border-radius: var(--radius-md); background: var(--surface-container-low);"></div>
        <div style="display: flex; justify-content: flex-end;">
          <button type="button" id="ex-next-btn" class="btn-primary" hidden>Next Question →</button>
        </div>
      `;
      bindMultipleChoice(q, qs.length);
    } else if (state.activeSession === 2) {
      body.innerHTML = `
        <div style="display: flex; justify-content: space-between; align-items: center;">
          <span class="mono-badge">${escapeHtml(sessObj.title)}</span>
          ${progressTag}
        </div>
        <div style="display: flex; align-items: center; gap: 12px; padding: 12px; border-radius: var(--radius-md); background: var(--surface-container-low);">
          <button type="button" id="ex-play-audio-btn" class="btn-primary" style="min-height: 40px; padding: 8px 14px;">🔊 Listen</button>
          <div>
            <p style="margin: 0; font-size: 16px; font-weight: 600;">${escapeHtml(q.blanked_sentence)}</p>
            <p style="margin: 4px 0 0; font-size: 12px; color: var(--on-surface-variant);">${escapeHtml(q.context_translation)}</p>
          </div>
        </div>
        <div style="display: grid; grid-template-columns: repeat(auto-fit, minmax(160px, 1fr)); gap: 8px;" id="ex-choices">
          ${q.choices.map((c) => `<button type="button" class="choice-btn" data-choice="${escapeHtml(c)}">${escapeHtml(c)}</button>`).join('')}
        </div>
        <div id="ex-feedback" hidden style="font-size: 13px; padding: 10px 12px; border-radius: var(--radius-md); background: var(--surface-container-low);"></div>
        <div style="display: flex; justify-content: flex-end;">
          <button type="button" id="ex-next-btn" class="btn-primary" hidden>Next Question →</button>
        </div>
      `;
      $('ex-play-audio-btn')?.addEventListener('click', () => {
        speakText(q.full_sentence, q.target_lang, state.speed);
        if (state.useYoutubeEmbed && state.ytPlayer && typeof state.ytPlayer.seekTo === 'function') {
          try {
            state.ytPlayer.seekTo(q.clip_start_sec, true);
            state.ytPlayer.playVideo();
          } catch (_) {}
        }
      });
      bindMultipleChoice(q, qs.length);
    } else {
      body.innerHTML = `
        <div style="display: flex; justify-content: space-between; align-items: center;">
          <span class="mono-badge">${escapeHtml(sessObj.title)}</span>
          ${progressTag}
        </div>
        <div>
          <p style="margin: 0; font-size: 15px; color: var(--on-surface-variant);">Recall the target word/phrase for:</p>
          <p style="margin: 4px 0; font-size: 20px; font-weight: 600;">"${escapeHtml(q.prompt_translation)}" <span class="mono-badge">${escapeHtml(q.part_of_speech)}</span></p>
          <p style="margin: 6px 0 0; font-size: 13px; color: var(--on-surface-variant);">Sentence clue: ${escapeHtml(q.blanked_sentence)}</p>
        </div>
        <form id="ex-recall-form" style="display: flex; gap: 8px; flex-wrap: wrap;">
          <input id="ex-recall-input" type="text" class="form-control" style="flex: 1; min-width: 200px;" placeholder="Type target word${q.phonetic_hint ? ' or Pinyin/Jyutping' : ''}..." required autocomplete="off" />
          <button type="submit" class="btn-primary">Check Answer</button>
          <button type="button" id="ex-hint-btn" class="btn-secondary">Show Hint</button>
        </form>
        <div id="ex-feedback" hidden style="font-size: 13px; padding: 10px 12px; border-radius: var(--radius-md); background: var(--surface-container-low);"></div>
        <div style="display: flex; justify-content: flex-end;">
          <button type="button" id="ex-next-btn" class="btn-primary" hidden>Next Question →</button>
        </div>
      `;

      $('ex-hint-btn')?.addEventListener('click', () => {
        const fb = $('ex-feedback');
        if (!fb) return;
        fb.hidden = false;
        fb.textContent = q.phonetic_hint
          ? `Phonetic hint: ${q.phonetic_hint} · Starts with "${q.correct_answer.slice(0, 1)}"`
          : `Starts with "${q.correct_answer.slice(0, 2)}..." (${q.correct_answer.length} chars)`;
      });

      $('ex-recall-form')?.addEventListener('submit', (ev) => {
        ev.preventDefault();
        if (state.questionAnswered) return;
        const val = ($('ex-recall-input')?.value || '').trim().toLowerCase();
        const accepted = (q.accepted_answers || [q.correct_answer]).map((a) => a.trim().toLowerCase());
        const ok = accepted.some((a) => a === val || a.replace(/\s+/g, '') === val.replace(/\s+/g, ''));
        state.questionAnswered = true;
        if (ok) state.sessionScore += 1;

        const fb = $('ex-feedback');
        if (fb) {
          fb.hidden = false;
          fb.innerHTML = ok
            ? `<strong style="color: var(--success);">Correct!</strong> ${escapeHtml(q.correct_answer)} ${q.phonetic_hint ? `(${escapeHtml(q.phonetic_hint)})` : ''}`
            : `<strong style="color: var(--error);">Answer:</strong> ${escapeHtml(q.correct_answer)} ${q.phonetic_hint ? `(${escapeHtml(q.phonetic_hint)})` : ''}`;
        }
        if ($('ex-next-btn')) $('ex-next-btn').hidden = false;
      });

      $('ex-next-btn')?.addEventListener('click', () => advanceExercise(qs.length));
    }
  }

  function bindMultipleChoice(q, totalCount) {
    state.questionAnswered = false;
    document.querySelectorAll('#ex-choices .choice-btn').forEach((btn) => {
      btn.addEventListener('click', () => {
        if (state.questionAnswered) return;
        state.questionAnswered = true;
        const picked = btn.getAttribute('data-choice');
        const ok = picked === q.correct_answer;
        if (ok) state.sessionScore += 1;

        document.querySelectorAll('#ex-choices .choice-btn').forEach((b) => {
          b.disabled = true;
          const v = b.getAttribute('data-choice');
          if (v === q.correct_answer) b.classList.add('is-correct');
          else if (b === btn && !ok) b.classList.add('is-wrong');
        });

        const fb = $('ex-feedback');
        if (fb) {
          fb.hidden = false;
          fb.textContent = ok
            ? `Correct! "${q.context_translation}"`
            : `Expected "${q.correct_answer}". Meaning in video: "${q.context_translation}"`;
        }
        if ($('ex-next-btn')) $('ex-next-btn').hidden = false;
      });
    });

    $('ex-next-btn')?.addEventListener('click', () => advanceExercise(totalCount));
  }

  async function advanceExercise(totalCount) {
    state.questionIdx += 1;
    state.questionAnswered = false;
    if (state.questionIdx >= totalCount) {
      const seg = currentSeg();
      if (seg) {
        try {
          const res = await api(`/api/exercises/${encodeURIComponent(seg.id)}/submit`, {
            method: 'POST',
            body: JSON.stringify({
              session: state.activeSession,
              score: state.sessionScore,
              total: totalCount,
            }),
          });
          state.currentSegments[state.currentSegmentIdx] = res.segment;
          if ($('tab-session-2')) {
            $('tab-session-2').disabled = !res.segment.session1_done;
            $('tab-session-2').textContent = res.segment.session1_done ? '2. Audio Cloze' : '2. Audio Cloze 🔒';
          }
          if ($('tab-session-3')) {
            $('tab-session-3').disabled = !res.segment.session2_done;
            $('tab-session-3').textContent = res.segment.session2_done ? '3. Active Recall' : '3. Active Recall 🔒';
          }
          renderSegmentRail();
          if (state.activeSession === 3) {
            showToast('Session 3 complete! Segment vocabulary mastered.');
          }
        } catch (err) {
          showToast(err.message);
        }
      }
    }
    renderExerciseQuestion();
  }

  // ---------- Event Wiring & Init ----------
  function bindEvents() {
    document.querySelectorAll('[data-nav]').forEach((el) => {
      el.addEventListener('click', (e) => {
        e.preventDefault();
        switchView(el.getAttribute('data-nav'));
      });
    });

    $('header-lang-pill')?.addEventListener('click', openOnboardingModal);
    $('edit-preferences-btn')?.addEventListener('click', openOnboardingModal);
    $('onb-close-btn')?.addEventListener('click', closeOnboardingModal);
    $('onboarding-modal')?.addEventListener('click', (e) => {
      if (e.target === $('onboarding-modal')) closeOnboardingModal();
    });

    // Auth & Account modal events
    $('open-auth-btn')?.addEventListener('click', openAuthModal);
    $('close-auth-modal')?.addEventListener('click', closeAuthModal);
    $('auth-modal')?.addEventListener('click', (e) => {
      if (e.target === $('auth-modal')) closeAuthModal();
    });
    $('auth-tab-login')?.addEventListener('click', () => setAuthMode('login'));
    $('auth-tab-register')?.addEventListener('click', () => setAuthMode('register'));
    $('auth-form')?.addEventListener('submit', handleAuthSubmit);
    $('auth-demo-login-btn')?.addEventListener('click', handleDemoLogin);
    $('auth-open-prefs-btn')?.addEventListener('click', () => {
      closeAuthModal();
      openOnboardingModal();
    });
    $('auth-logout-btn')?.addEventListener('click', handleLogout);

    document.addEventListener('keydown', (e) => {
      if (e.key !== 'Escape') return;
      const authModal = $('auth-modal');
      if (authModal && !authModal.hidden) {
        closeAuthModal();
        return;
      }
      const onbModal = $('onboarding-modal');
      if (onbModal && !onbModal.hidden) {
        closeOnboardingModal();
      }
    });
    $('back-to-discover-btn')?.addEventListener('click', () => switchView(state.lastListView || 'explore'));

    // Discover Lesson Setup sidebar controls
    $('setup-native-select')?.addEventListener('change', async (e) => {
      try {
        await saveProfilePayload({ native_lang: e.target.value, onboarding_completed: true });
      } catch (err) {
        renderProfileUI();
        showToast(err.message);
      }
    });

    $('setup-target-menu')?.querySelectorAll('.target-lang-item').forEach((btn) => {
      btn.addEventListener('click', async () => {
        const nextTarget = btn.getAttribute('data-target-lang');
        if (!nextTarget) return;
        try {
          const payload = { target_lang: nextTarget, onboarding_completed: true };
          if (nextTarget === 'zh-Hans') payload.chinese_script = 'simplified';
          else if (nextTarget === 'zh-Hant') payload.chinese_script = 'traditional';
          await saveProfilePayload(payload);
        } catch (err) {
          showToast(err.message);
        }
      });
    });

    $('setup-cefr-menu')?.querySelectorAll('.cefr-item').forEach((btn) => {
      btn.addEventListener('click', async () => {
        const nextCefr = btn.getAttribute('data-cefr');
        if (!nextCefr) return;
        try {
          await saveProfilePayload({ cefr_level: nextCefr, onboarding_completed: true });
        } catch (err) {
          showToast(err.message);
        }
      });
    });

    $('toggle-advanced-ingest')?.addEventListener('click', () => {
      const panel = $('yt-advanced-panel');
      const toggle = $('toggle-advanced-ingest');
      if (!panel) return;
      panel.hidden = !panel.hidden;
      if (toggle) {
        toggle.setAttribute('aria-expanded', String(!panel.hidden));
        toggle.textContent = panel.hidden
          ? '+ Optional: Custom clip range or paste transcript (.srt / .vtt / text)'
          : '− Optional: Custom clip range or paste transcript (.srt / .vtt / text)';
      }
    });

    $('youtube-ingest-form')?.addEventListener('submit', handleIngestSubmit);

    // Scenario selector pills (Target Immersion vs Native Video -> Target)
    $('source-mode-group')?.querySelectorAll('.chip-btn').forEach((btn) => {
      btn.addEventListener('click', () => {
        state.sourceMode = btn.getAttribute('data-source-mode') || 'target';
        $('source-mode-group')?.querySelectorAll('.chip-btn').forEach((b) => {
          b.setAttribute('aria-pressed', String(b === btn));
        });
      });
    });
    $('ingest-target-lang')?.addEventListener('change', updateSourceModeLabels);

    // Phonetics toggles (Discover setup sidebar & Lesson stage)
    [$('setup-phonetics-toggle'), $('lesson-phonetics-toggle')].filter(Boolean).forEach((btn) => {
      btn.addEventListener('click', async () => {
        const nextVal = !(state.profile?.show_phonetics ?? true);
        try {
          await saveProfilePayload({ show_phonetics: nextVal });
          if (state.view === 'lesson') renderLessonStage();
        } catch (err) {
          renderProfileUI();
          showToast(err.message);
        }
      });
    });

    // Explore Filters sidebar (Target Language, CEFR Level, Interest Categories)
    $('explore-lang-menu')?.querySelectorAll('[data-explore-lang]').forEach((btn) => {
      btn.addEventListener('click', () => {
        state.exploreLang = btn.getAttribute('data-explore-lang') || 'all';
        syncExploreFilterUI();
        renderVideoGrid();
      });
    });

    $('explore-cefr-menu')?.querySelectorAll('[data-explore-cefr]').forEach((btn) => {
      btn.addEventListener('click', () => {
        const chosen = btn.getAttribute('data-explore-cefr') || 'all';
        state.exploreCefr = state.exploreCefr === chosen ? 'all' : chosen;
        syncExploreFilterUI();
        renderVideoGrid();
      });
    });

    $('explore-cefr-reset')?.addEventListener('click', () => {
      state.exploreCefr = 'all';
      syncExploreFilterUI();
      renderVideoGrid();
    });

    $('interest-filter-row')?.querySelectorAll('.chip-btn').forEach((chip) => {
      chip.addEventListener('click', () => {
        state.activeFilter = chip.getAttribute('data-filter') || 'all';
        syncExploreFilterUI();
        loadDiscover();
      });
    });

    // Player controls
    $('player-play-btn')?.addEventListener('click', togglePlayback);
    $('player-replay-line-btn')?.addEventListener('click', () => {
      const line = getActiveLine();
      if (line) {
        seekTo(line.start_sec);
        speakText(line.target_text, state.currentVideo?.target_lang || 'en', state.speed);
      }
    });
    $('player-speak-btn')?.addEventListener('click', () => {
      const line = getActiveLine();
      if (line) speakText(line.target_text, state.currentVideo?.target_lang || 'en', state.speed);
    });
    $('player-scrubber-track')?.addEventListener('click', (e) => {
      const seg = currentSeg();
      if (!seg) return;
      const rect = e.currentTarget.getBoundingClientRect();
      if (!rect.width) return;
      const ratio = Math.max(0, Math.min(1, (e.clientX - rect.left) / rect.width));
      seekTo(seg.start_sec + ratio * (seg.end_sec - seg.start_sec));
    });
    $('player-scrubber-track')?.addEventListener('keydown', (e) => {
      const seg = currentSeg();
      if (!seg) return;
      if (e.key === 'ArrowRight') {
        e.preventDefault();
        seekTo(state.currentTimeSec + 5);
      } else if (e.key === 'ArrowLeft') {
        e.preventDefault();
        seekTo(state.currentTimeSec - 5);
      } else if (e.key === 'Home') {
        e.preventDefault();
        seekTo(seg.start_sec);
      } else if (e.key === 'End') {
        e.preventDefault();
        seekTo(seg.end_sec);
      }
    });
    $('toggle-yt-mode-btn')?.addEventListener('click', () => {
      state.useYoutubeEmbed = !state.useYoutubeEmbed;
      if (state.useYoutubeEmbed) {
        mountYouTubePlayer();
      } else {
        stopPlayback();
        if ($('yt-player-mount')) $('yt-player-mount').hidden = true;
        if ($('study-player-visual')) $('study-player-visual').hidden = false;
        syncYtModeButton();
      }
    });

    // Speed pills
    document.querySelectorAll('.speed-pill').forEach((pill) => {
      pill.addEventListener('click', () => {
        state.speed = Number(pill.getAttribute('data-speed'));
        document.querySelectorAll('.speed-pill').forEach((p) => p.setAttribute('aria-pressed', String(p === pill)));
        if (state.ytPlayer && typeof state.ytPlayer.setPlaybackRate === 'function') {
          try {
            state.ytPlayer.setPlaybackRate(state.speed);
          } catch (_) {}
        }
      });
    });

    // 4-step strictly locked stage buttons
    [1, 2, 3, 4].forEach((n) => {
      $(`step-btn-${n}`)?.addEventListener('click', () => {
        const seg = currentSeg();
        if (!seg) return;
        if (n === 2 && !seg.watch2_unlocked) {
          showToast('Watch 2 unlocks once Watch 1 reaches 90% coverage.');
          return;
        }
        if (n === 3 && !seg.watch3_unlocked) {
          showToast('Watch 3 unlocks once Watch 2 reaches 90% coverage.');
          return;
        }
        if (n === 4 && !seg.practice_unlocked) {
          showToast('Practice Sessions unlock once Watch 3 reaches 90% coverage.');
          return;
        }
        stopPlayback();
        state.watchStage = n;
        state.currentTimeSec = seg.start_sec;
        state.lastSpokenLineIdx = -1;
        renderLessonStage();
      });
    });

    // Exercise session tabs
    [1, 2, 3].forEach((n) => {
      $(`tab-session-${n}`)?.addEventListener('click', () => {
        const seg = currentSeg();
        if (!seg) return;
        if (n === 2 && !seg.session1_done) return;
        if (n === 3 && !seg.session2_done) return;
        state.activeSession = n;
        state.questionIdx = 0;
        state.sessionScore = 0;
        state.questionAnswered = false;
        renderExerciseQuestion();
      });
    });

    // Preferences & Onboarding modal form + Gemini key testing
    $('test-gemini-key-btn')?.addEventListener('click', testGeminiKey);

    $('onboarding-form')?.addEventListener('submit', async (e) => {
      e.preventDefault();
      const keyInput = $('prof-gemini-key');
      if (keyInput) {
        const keyVal = (keyInput.value || '').trim();
        if (keyVal) localStorage.setItem('lingoloop_gemini_key', keyVal);
        else localStorage.removeItem('lingoloop_gemini_key');
      }
      try {
        const showPhonetics = $('onb-show-phonetics')
          ? $('onb-show-phonetics').value === 'true'
          : (state.profile?.show_phonetics ?? true);
        const targetLang = $('onb-target')?.value || state.profile?.target_lang || 'zh-Hans';
        const payload = {
          native_lang: $('onb-native')?.value || state.profile?.native_lang || 'en',
          target_lang: targetLang,
          cefr_level: $('onb-cefr')?.value || state.profile?.cefr_level || 'B1',
          show_phonetics: showPhonetics,
          interests: getSelectedInterests('onb-interests-chips'),
          onboarding_completed: true,
        };
        if (targetLang === 'zh-Hant') payload.chinese_script = 'traditional';
        else if (targetLang === 'zh-Hans') payload.chinese_script = 'simplified';
        await saveProfilePayload(payload);
        closeOnboardingModal();
        if (state.view === 'lesson') {
          renderLessonHeader();
          renderLessonStage();
        }
        loadDiscover();
      } catch (err) {
        showToast(err.message);
      }
    });
  }

  async function boot() {
    initTheme();
    initAmbientGlow();
    bindEvents();
    if ('serviceWorker' in navigator) {
      navigator.serviceWorker.register('/sw.js').catch(() => {});
    }
    await loadAuthMe();
    await loadProfile();
    await loadDiscover();
  }

  boot().catch((err) => {
    console.error(err);
    showToast('Failed to load LingoLoop');
  });
})();
