function dashboard() {
  return {
    games: [],
    articles: [],
    lastUpdate: '',
    error: '',
    lang: localStorage.getItem('lang') || 'ja',
    i18nData: window.__i18n || {},
    reviewScoreJa: (window.__i18n || {}).reviewScoreJa || {},

    searchQuery: '',
    selectedGenres: [],
    saleFilter: 'off',
    showOnlyWithArticle: false,
    sortKey: 'added',
    confirmedAgeApps: {},
    sidebarOpen: false,
    isMobile: window.matchMedia('(max-width: 768px)').matches,
    pageSize: window.matchMedia('(max-width: 768px)').matches ? 12 : 24,
    visibleCount: window.matchMedia('(max-width: 768px)').matches ? 12 : 24,

    t(key) {
      return (this.i18nData[this.lang] || this.i18nData.ja || {})[key] || key;
    },

    switchLang(l) {
      this.lang = l;
      localStorage.setItem('lang', l);
      this.selectedGenres = [];
    },

    gameName(g) {
      return (this.lang === 'en' ? g.name_en : g.name_ja) || g.name || '';
    },

    gameDesc(g) {
      if (this.lang === 'en') return g.short_description_en || g.short_description || '';
      const ja = g.short_description_ja || g.short_description || '';
      // Steam側に日本語説明がないゲームは、games.json の一言コメントで代用する
      if (g.comment && !/[\u3040-\u30ff\u4e00-\u9fff]/.test(ja)) return g.comment;
      return ja;
    },

    gameRelease(g) {
      return (this.lang === 'en' ? g.release_date_en : g.release_date_ja) || g.release_date || '';
    },

    gameGenres(g) {
      const tags = this.lang === 'en' ? g.tags_en : g.tags_ja;
      if (tags && tags.length > 0) return tags;
      return (this.lang === 'en' ? g.genres_en : g.genres_ja) || g.genres || [];
    },

    gameMainGenres(g) {
      const genres = (this.lang === 'en' ? g.genres_en : g.genres_ja) || g.genres || [];
      if (genres.length > 0) return genres;
      const tags = this.lang === 'en' ? g.tags_en : g.tags_ja;
      return (tags || []).slice(0, 3);
    },

    // 何のゲームかを短く言う行。日本語は games.json の一言、英語は Steam のジャンル
    gameKind(g) {
      return (this.lang === 'ja' && g.comment) || this.gameMainGenres(g).slice(0, 3).join(' / ');
    },

    isR18(g) {
      return (g.required_age || 0) >= 18;
    },

    isAgeConfirmed(g) {
      return !!this.confirmedAgeApps[g.appid];
    },

    confirmAge(appid) {
      this.confirmedAgeApps[appid] = true;
    },

    reviewText(g) {
      const desc = g.review_score_desc || '';
      if (!desc) return '';
      if (this.lang === 'ja') {
        return this.reviewScoreJa[desc] || desc;
      }
      return desc;
    },

    get featuredGame() {
      return this.games.find(g => g.featured) || null;
    },

    get mainGames() {
      return this.games.filter(g => !g.coming_soon && !g.free_section && !g.tool);
    },

    get visibleGames() {
      return this.filteredGames.slice(0, this.visibleCount);
    },

    get activeFilterCount() {
      return this.selectedGenres.length + (this.saleFilter !== 'off' ? 1 : 0) + (this.showOnlyWithArticle ? 1 : 0);
    },

    get onSaleGames() {
      return this.games.filter(g => g.discount_percent > 0 && !g.coming_soon && !g.tool);
    },

    get comingSoonGames() {
      return this.games.filter(g => g.coming_soon);
    },

    get freeGames() {
      return this.games.filter(g => g.free_section);
    },

    get toolGames() {
      return this.games.filter(g => g.tool);
    },

    articlePath(slug) {
      return this.lang === 'en' ? `articles/en/${slug}.html` : `articles/${slug}.html`;
    },

    get siteArticles() {
      return this.articles
        .filter(a => !a.appid && a.lang === this.lang)
        .sort((a, b) => (a.order || 999) - (b.order || 999));
    },

    get allMainGenres() {
      const excluded = this.lang === 'en'
        ? ['Indie', 'Early Access']
        : ['インディー', '早期アクセス'];
      const counts = {};
      this.games.filter(g => !g.coming_soon && !g.free_section && !g.tool).forEach(g => {
        const genres = (this.lang === 'en' ? g.genres_en : g.genres_ja) || g.genres || [];
        genres.forEach(genre => {
          if (!excluded.includes(genre)) counts[genre] = (counts[genre] || 0) + 1;
        });
      });
      return Object.entries(counts)
        .map(([name, count]) => ({ name, count }))
        .sort((a, b) => b.count - a.count);
    },

    get allTags() {
      const genreNames = new Set(this.allMainGenres.map(g => g.name));
      const excluded = this.lang === 'en'
        ? ['Singleplayer', 'Multiplayer', 'Indie', 'Early Access', 'Replay Value', 'Moddable']
        : ['シングルプレイヤー', 'マルチプレイヤー', 'インディー', '早期アクセス', 'リプレイ性', 'MOD導入可能'];
      const counts = {};
      this.games.filter(g => !g.coming_soon && !g.free_section && !g.tool).forEach(g => {
        const tags = (this.lang === 'en' ? g.tags_en : g.tags_ja) || [];
        tags.forEach(tag => {
          if (!excluded.includes(tag) && !genreNames.has(tag)) {
            counts[tag] = (counts[tag] || 0) + 1;
          }
        });
      });
      return Object.entries(counts)
        .filter(([_, count]) => count >= 3)
        .map(([name, count]) => ({ name, count }))
        .sort((a, b) => b.count - a.count);
    },

    get isFiltering() {
      return this.searchQuery || this.selectedGenres.length > 0
        || this.saleFilter !== 'off' || this.showOnlyWithArticle;
    },

    get filteredGames() {
      let result = this.mainGames;

      if (this.searchQuery) {
        const q = this.searchQuery.toLowerCase();
        result = result.filter(g =>
          (g.name_en || g.name || '').toLowerCase().includes(q) ||
          (g.name_ja || '').toLowerCase().includes(q) ||
          (g.short_description || '').toLowerCase().includes(q) ||
          (g.comment || '').toLowerCase().includes(q)
        );
      }

      if (this.selectedGenres.length > 0) {
        result = result.filter(g => {
          const genres = this.gameMainGenres(g);
          const tags = (this.lang === 'en' ? g.tags_en : g.tags_ja) || [];
          const all = [...new Set([...genres, ...tags])];
          return this.selectedGenres.some(s => all.includes(s));
        });
      }

      if (this.saleFilter === 'low') {
        result = result.filter(g => g.low_months > 0);
      } else if (this.saleFilter !== 'off') {
        const minDiscount = { all: 1, sale90: 90, sale80: 80, sale70: 70, sale60: 60, sale50: 50, sale40: 40, sale30: 30, sale20: 20, sale10: 10 }[this.saleFilter] || 1;
        result = result.filter(g => (g.discount_percent || 0) >= minDiscount);
      }

      if (this.showOnlyWithArticle) {
        result = result.filter(g => g.has_article);
      }


      result = [...result].sort((a, b) => {
        switch (this.sortKey) {
          case 'added':
            return (b.added_order ?? -1) - (a.added_order ?? -1);
          case 'name':
            return (this.gameName(a)).localeCompare(this.gameName(b), this.lang);
          case 'price_asc':
            return (a.price_final || 0) - (b.price_final || 0);
          case 'price_desc':
            return (b.price_final || 0) - (a.price_final || 0);
          case 'review':
            const aRate = a.total_reviews ? a.total_positive / a.total_reviews : -1;
            const bRate = b.total_reviews ? b.total_positive / b.total_reviews : -1;
            return bRate - aRate;
          case 'discount':
            return (b.discount_percent || 0) - (a.discount_percent || 0);
          default:
            return 0;
        }
      });

      return result;
    },

    toggleGenre(genre) {
      const idx = this.selectedGenres.indexOf(genre);
      if (idx === -1) {
        this.selectedGenres.push(genre);
      } else {
        this.selectedGenres.splice(idx, 1);
      }
    },

    clearFilters() {
      this.searchQuery = '';
      this.selectedGenres = [];
      this.saleFilter = 'off';
      this.showOnlyWithArticle = false;
    },

    lowText(g) {
      if (!g.low_months) return '';
      const y = Math.floor(g.low_months / 12);
      if (this.lang === 'en') return y ? `${y}-year low` : `${g.low_months}-month low`;
      return y ? `${y}年で最安` : `${g.low_months}か月で最安`;
    },

    // 広告ブロックなどで広告の読み込み自体が止まっているときは、枠を詰める
    // （読み込めたが広告が無いときは style.css の data-ad-status="unfilled" で詰める）
    hideDeadAd(el) {
      setTimeout(() => {
        if (!(window.adsbygoogle && window.adsbygoogle.loaded)) el.style.display = 'none';
      }, 5000);
    },

    formatYen(amount) {
      if (!amount) return '';
      const yen = Math.round(amount / 100);
      return `¥${yen.toLocaleString()}`;
    },

    async init() {
      // 条件が変わったら表示件数を先頭ページに戻す
      ['searchQuery', 'selectedGenres', 'saleFilter', 'showOnlyWithArticle', 'sortKey', 'lang'].forEach(key => {
        this.$watch(key, () => { this.visibleCount = this.pageSize; });
      });
      const mq = window.matchMedia('(max-width: 768px)');
      mq.addEventListener('change', e => {
        this.isMobile = e.matches;
        if (!e.matches) this.sidebarOpen = false;
      });
      this.$watch('sidebarOpen', open => {
        document.documentElement.classList.toggle('drawer-open', open && this.isMobile);
      });
      document.addEventListener('keydown', e => {
        if (e.key === 'Escape' && this.sidebarOpen) this.sidebarOpen = false;
      });

      try {
        const cb = Math.floor(Date.now() / 60000);
        const [gamesResp, articlesResp] = await Promise.all([
          fetch(`data/games.json?_=${cb}`),
          fetch(`data/articles.json?_=${cb}`),
        ]);

        if (gamesResp.ok) {
          const data = await gamesResp.json();
          this.games = data.games || [];
          this.lastUpdate = data.date || '';
        }

        if (articlesResp.ok) {
          this.articles = await articlesResp.json();
        }
        // Alpine動的テンプレート内の広告をpush
        this.$nextTick(() => {
          document.querySelectorAll('.ad-slot-inline .adsbygoogle').forEach(ins => {
            if (!ins.dataset.adsbygooglePushed) {
              try {
                (window.adsbygoogle = window.adsbygoogle || []).push({});
                ins.dataset.adsbygooglePushed = '1';
              } catch (e) { /* ignore */ }
            }
          });
        });
      } catch (e) {
        this.error = this.t('loadError');
        console.error(e);
      }
    },
  };
}
