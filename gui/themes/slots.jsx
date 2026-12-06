// Which theme replaces which part of the window (gui/lib/slots.js). A theme that brings its own
// components keeps them in gui/themes/<id>/ and adds one line to THEME_SLOTS, e.g.
//   import { TacticalSidebar } from './tactical/chrome.jsx';
//   tactical: { Sidebar: TacticalSidebar },
// A theme can draw a page its own way too: `pages: { feed: TacticalFeedView }` (any of
// PAGE_NAMES in lib/slots.js). The view gets what the page's hook returns (useFeedPage in
// pages/feed-logic.js, useQueuePage in pages/queue-logic.js, and so on for vault, analytics,
// signal and config); Classic's views (ClassicFeedView, ClassicQueueView…) show how.
import { Sidebar, TopBar, StatusBar } from '../components/chrome.jsx';
import { LoadingScreen } from '../components/loading.jsx';
import { VictoryOverlay } from '../components/victory.jsx';
import { TitleBar } from '../components/titlebar.jsx';
import { ClassicFeedView } from '../pages/feed.jsx';
import { ClassicQueueView } from '../pages/queue.jsx';
import { ClassicVaultView } from '../pages/vault.jsx';
import { ClassicAnalyticsView } from '../pages/analytics.jsx';
import { ClassicSignalView } from '../pages/signal.jsx';
import { ClassicConfigView } from '../pages/config.jsx';
import { THEMES } from '../lib/constants.js';
import { resolveSlots, registryProblems } from '../lib/slots.js';
import { TacticalSidebar, TacticalTopBar, TacticalStatusBar, TacticalPageFrame } from './tactical/chrome.jsx';
import { TacticalLoadingScreen } from './tactical/splash.jsx';
import { TacticalFeedView } from './tactical/feed.jsx';
import { TacticalVaultView } from './tactical/vault.jsx';
import { TacticalQueueView } from './tactical/queue.jsx';
import { TacticalAnalyticsView } from './tactical/analytics.jsx';
import { TacticalSignalView } from './tactical/signal.jsx';
import { TacticalConfigView } from './tactical/config.jsx';
import { TacticalVictory } from './tactical/victory.jsx';
import { ArchiveSidebar, ArchiveTopBar, ArchiveStatusBar, ArchivePageFrame } from './archive/chrome.jsx';
import { ArchiveLoadingScreen } from './archive/splash.jsx';
import { ArchiveFeedView } from './archive/feed.jsx';
import { ArchiveVaultView } from './archive/vault.jsx';
import { ArchiveQueueView } from './archive/queue.jsx';
import { ArchiveAnalyticsView } from './archive/analytics.jsx';
import { ArchiveSignalView } from './archive/signal.jsx';
import { ArchiveConfigView } from './archive/config.jsx';
import { ArchiveVictory } from './archive/victory.jsx';
import {
  StudioSidebar, StudioTopBar, StudioPageFrame, StudioStatusBar, StudioLoadingScreen, StudioVictory,
} from './studio/chrome.jsx';
import { StudioFeedView } from './studio/feed.jsx';
import { StudioVaultView } from './studio/vault.jsx';
import { StudioQueueView } from './studio/queue.jsx';
import { StudioConfigView } from './studio/config.jsx';
import { StudioSignalView } from './studio/signal.jsx';
import { StudioAnalyticsView } from './studio/analytics.jsx';

// Classic's frame around the current page: nothing (a theme can add a header, rails, a backdrop)
function PageFrame({ children }) {
  return children;
}

export const DEFAULT_SLOTS = {
  Sidebar, TopBar, StatusBar, LoadingScreen, PageFrame, Victory: VictoryOverlay, TitleBar,
  pages: {
    feed: ClassicFeedView, queue: ClassicQueueView, vault: ClassicVaultView, analytics: ClassicAnalyticsView,
    signal: ClassicSignalView, config: ClassicConfigView,
  },
};

export const THEME_SLOTS = {
  archive: {
    Sidebar: ArchiveSidebar, TopBar: ArchiveTopBar, StatusBar: ArchiveStatusBar,
    LoadingScreen: ArchiveLoadingScreen, PageFrame: ArchivePageFrame, Victory: ArchiveVictory,
    pages: {
      feed: ArchiveFeedView, queue: ArchiveQueueView, vault: ArchiveVaultView, analytics: ArchiveAnalyticsView,
      signal: ArchiveSignalView, config: ArchiveConfigView,
    },
  },
  studio: {
    Sidebar: StudioSidebar, TopBar: StudioTopBar, StatusBar: StudioStatusBar,
    LoadingScreen: StudioLoadingScreen, PageFrame: StudioPageFrame, Victory: StudioVictory,
    pages: {
      feed: StudioFeedView, queue: StudioQueueView, vault: StudioVaultView, analytics: StudioAnalyticsView,
      signal: StudioSignalView, config: StudioConfigView,
    },
  },
  tactical: {
    Sidebar: TacticalSidebar, TopBar: TacticalTopBar, StatusBar: TacticalStatusBar,
    LoadingScreen: TacticalLoadingScreen, PageFrame: TacticalPageFrame, Victory: TacticalVictory,
    pages: { feed: TacticalFeedView, queue: TacticalQueueView, vault: TacticalVaultView, analytics: TacticalAnalyticsView,
      signal: TacticalSignalView, config: TacticalConfigView },
  },
};

const problems = registryProblems(THEME_SLOTS, THEMES.map(t => t.id));
if (problems.length) console.error('Theme slots: ' + problems.join('; '));

export const themeSlots = theme => resolveSlots(DEFAULT_SLOTS, THEME_SLOTS, theme);
