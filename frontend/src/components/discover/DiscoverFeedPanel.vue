<template>
  <section class="flex flex-col gap-6">
    <div
      class="flex flex-wrap items-center justify-between gap-4 rounded-[3px] border border-line-2 bg-surface px-4 py-3.5"
    >
      <div class="flex flex-wrap items-center gap-3">
        <span
          class="hud-badge border border-accent/40 bg-accent/10 px-2.5 py-1 text-[11px] font-semibold text-accent"
        >
          AUTO-RECOMMEND FEED
        </span>
        <span class="font-mono text-xs text-muted">
          {{ tracks.length }} TRACKS // {{ m3uLabel }}
        </span>
        <span
          v-if="feed.auto_download_discover"
          class="hud-badge border border-cyan/40 bg-cyan/10 px-2 py-0.5 text-[10px] font-semibold text-cyan"
        >
          AUTO-PULL: ON (MAX 5)
        </span>
      </div>
      <div class="flex items-center gap-2">
        <RouterLink
          :to="{ name: 'Settings', params: { section: 'sources' } }"
          class="hud-badge flex h-9 items-center gap-1.5 border border-line-3 bg-surface-2 px-3 text-[11px] font-semibold text-fg-3 hover:border-cyan hover:text-cyan"
        >
          <AppIcon name="cookie" :size="14" />
          <span>FEED COOKIES</span>
        </RouterLink>
        <UiButton
          variant="primary"
          size="sm"
          icon="refresh"
          :loading="refreshing"
          @click="refreshFeed"
        >
          {{ refreshing ? 'SCANNING...' : 'REFRESH FEED' }}
        </UiButton>
      </div>
    </div>

    <div v-if="loading && !tracks.length" class="flex flex-col gap-3">
      <UiSkeletonRows :count="6" action label="Scanning recommendation sources..." />
    </div>

    <div v-else class="flex flex-col gap-8">
      <div
        v-for="group in groups"
        :key="group.id"
        class="flex flex-col gap-3 rounded-[3px] border border-line-2 bg-surface/60 p-4"
      >
        <div class="flex flex-wrap items-center justify-between gap-2 border-b border-line pb-2.5">
          <div class="flex items-center gap-2.5">
            <AppIcon :name="group.icon" :size="17" :class="group.iconClass" />
            <h3 class="text-display text-base font-bold tracking-wider uppercase">
              {{ group.title }}
            </h3>
            <span class="font-mono text-xs text-faint">[{{ group.items.length }}]</span>
          </div>
          <span
            class="hud-badge border px-2 py-0.5 text-[10px] font-semibold"
            :class="statusClass(group.status)"
          >
            {{ statusLabel(group.status) }}
          </span>
        </div>

        <p v-if="!group.items.length" class="py-2 font-mono text-xs text-muted">
          <template v-if="group.status === 'unconfigured' || group.status === 'missing'">
            No cookie jar configured for {{ group.title }}. Set its path in Settings → Audio sources (strictly feed-only; downloads stay cookie-free).
          </template>
          <template v-else-if="group.status === 'expired'">
            Feed cookies appear expired or rejected. Refresh your feed-only cookie file in Settings.
          </template>
          <template v-else>
            No new tracks in this bucket right now. Click REFRESH FEED to scan again.
          </template>
        </p>

        <div v-else class="flex flex-col divide-y divide-line">
          <div
            v-for="track in group.items"
            :key="trackKey(track)"
            class="group flex flex-wrap items-center gap-3 py-2.5 sm:flex-nowrap"
          >
            <CoverArt
              :src="track.cover_url"
              :name="track.album_name || track.title"
              rounded="rounded-[2px]"
              :letter-size="14"
              class="size-12 shrink-0 border border-line-3"
            />
            <div class="min-w-0 flex-1">
              <p class="truncate text-sm font-semibold text-fg">
                {{ track.title || track.name }}
              </p>
              <p class="truncate text-xs text-muted">
                {{ track.artist || 'Unknown artist' }}
                <span v-if="track.reason" class="ml-2 font-mono text-[10px] text-cyan/80">
                  // {{ track.reason }}
                </span>
              </p>
            </div>
            <span class="tabular font-mono text-xs text-faint">
              {{ track.duration ? formatDuration(track.duration) : '--:--' }}
            </span>
            <div class="flex shrink-0 items-center gap-1.5">
              <button
                type="button"
                class="hud-badge flex h-8 items-center gap-1.5 border border-accent/50 bg-accent/12 px-2.5 text-[10px] font-semibold text-accent transition-colors hover:bg-accent hover:text-on-accent"
                title="Queue download via cookie-free yt-dlp"
                @click="queueTrack(track)"
              >
                <AppIcon name="download" :size="13" />
                <span>QUEUE</span>
              </button>
              <button
                type="button"
                class="hud-badge flex h-8 items-center gap-1.5 border border-cyan/50 bg-cyan/10 px-2.5 text-[10px] font-semibold text-cyan transition-colors hover:bg-cyan hover:text-[#07070a]"
                :disabled="soulseek.getState(track) === 'downloading'"
                title="Pull lossless FLAC via Soulseek (sockseek.exe)"
                @click="soulseek.pullSong(track)"
              >
                <AppIcon
                  :name="soulseek.getState(track) === 'downloading' ? 'refresh' : 'soulseek'"
                  :size="13"
                  :class="soulseek.getState(track) === 'downloading' ? 'animate-spin' : ''"
                />
                <span>{{ soulseek.getState(track) === 'downloading' ? 'PULLING' : 'FLAC' }}</span>
              </button>
              <button
                type="button"
                class="hud-badge flex size-8 items-center justify-center border border-line-3 bg-surface-2 text-muted transition-colors hover:border-danger hover:text-danger"
                title="Dismiss track"
                aria-label="Dismiss track"
                @click="dismissTrack(track)"
              >
                <AppIcon name="x" :size="13" />
              </button>
            </div>
          </div>
        </div>
      </div>
    </div>
  </section>
</template>

<script setup>
import { computed, onMounted, ref } from 'vue'
import AppIcon from '/src/components/ui/AppIcon.vue'
import CoverArt from '/src/components/ui/CoverArt.vue'
import UiButton from '/src/components/ui/UiButton.vue'
import UiSkeletonRows from '/src/components/ui/UiSkeletonRows.vue'
import API from '/src/model/api'
import { useDownloadManager } from '/src/model/download'
import { useSoulseek } from '/src/model/soulseek'
import { useUi } from '/src/model/ui'
import { formatDuration } from '/src/lib/format'

const dm = useDownloadManager()
const soulseek = useSoulseek()
const ui = useUi()

const loading = ref(true)
const refreshing = ref(false)
const feed = ref({
  tracks: [],
  sources: {
    ytmusic: { status: 'unconfigured', count: 0 },
    soundcloud: { status: 'unconfigured', count: 0 },
    library_graph: { status: 'ready', count: 0 },
  },
  m3u_path: 'SOULKILLER_Discover.m3u',
  auto_download_discover: false,
  updated_at: 0,
})

const tracks = computed(() => feed.value.tracks || [])
const m3uLabel = computed(() => 'SOULKILLER_Discover.m3u')

function trackKey(track) {
  return track.url || track.song_id || `${track.artist}-${track.title}`
}

const groups = computed(() => {
  const list = tracks.value
  const sources = feed.value.sources || {}
  return [
    {
      id: 'ytmusic',
      title: 'YT Music Feed',
      icon: 'youtube-music',
      iconClass: 'text-accent',
      status: sources.ytmusic?.status || 'unconfigured',
      items: list.filter((t) => t.source_feed === 'ytmusic'),
    },
    {
      id: 'soundcloud',
      title: 'SoundCloud Stream',
      icon: 'soundcloud',
      iconClass: 'text-src-soundcloud',
      status: sources.soundcloud?.status || 'unconfigured',
      items: list.filter((t) => t.source_feed === 'soundcloud'),
    },
    {
      id: 'library_graph',
      title: 'Based on Your Library',
      icon: 'soulseek',
      iconClass: 'text-cyan',
      status: sources.library_graph?.status || 'ok',
      items: list.filter((t) => t.source_feed === 'library_graph'),
    },
  ]
})

function statusLabel(status) {
  if (status === 'ok') return 'FEED // ONLINE'
  if (status === 'expired') return 'COOKIE // EXPIRED'
  if (status === 'missing') return 'FILE // NOT FOUND'
  if (status === 'unconfigured') return 'COOKIE // NOT SET'
  if (status === 'ready') return 'STANDBY'
  return String(status || 'UNKNOWN').toUpperCase()
}

function statusClass(status) {
  if (status === 'ok') return 'border-cyan/50 bg-cyan/10 text-cyan'
  if (status === 'expired' || status === 'missing') return 'border-danger/50 bg-danger/10 text-danger'
  return 'border-line-3 bg-surface-2 text-muted'
}

async function loadFeed() {
  loading.value = true
  try {
    const res = await API.getDiscoverFeed()
    feed.value = res.data || feed.value
    if (!feed.value.updated_at && !feed.value.tracks?.length) {
      await refreshFeed()
    }
  } catch (err) {
    ui.toast(err?.response?.data?.detail || 'Failed to load Discover feed', {
      kind: 'error',
    })
  } finally {
    loading.value = false
  }
}

async function refreshFeed() {
  if (refreshing.value) return
  refreshing.value = true
  try {
    const res = await API.refreshDiscoverFeed()
    feed.value = res.data || feed.value
    const count = (feed.value.tracks || []).length
    ui.toast(`DISCOVER // Synced ${count} recommendations`, { kind: 'success' })
  } catch (err) {
    ui.toast(err?.response?.data?.detail || 'Discover refresh failed', {
      kind: 'error',
    })
  } finally {
    refreshing.value = false
  }
}

function queueTrack(track) {
  dm.queue({
    song_id: track.song_id || track.url,
    name: track.title || track.name,
    artists: track.artists?.length ? track.artists : [track.artist].filter(Boolean),
    artist: track.artist || '',
    album_name: track.album_name || '',
    cover_url: track.cover_url || '',
    duration: track.duration || 0,
    url: track.url,
    youtube_id: track.youtube_id || undefined,
    soundcloud_url: track.soundcloud_url || undefined,
  })
  ui.toast(`QUEUE // Added ${track.title || track.name}`, { kind: 'success' })
}

async function dismissTrack(track) {
  const k = trackKey(track)
  feed.value = {
    ...feed.value,
    tracks: (feed.value.tracks || []).filter((t) => trackKey(t) !== k),
  }
  try {
    await API.dismissDiscoverTrack({
      artist: track.artist || '',
      title: track.title || track.name || '',
      url: track.url || '',
      song_id: track.song_id || '',
    })
  } catch {
    // Keep dismissed in UI
  }
}

onMounted(loadFeed)
</script>
