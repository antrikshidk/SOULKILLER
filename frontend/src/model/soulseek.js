import { reactive } from 'vue'
import { useLocalStorage } from '@vueuse/core'
import API from '/src/model/api'
import { useLibrary } from '/src/model/library'
import { useUi } from '/src/model/ui'

const soulseekMode = useLocalStorage('soulkiller-soulseek-mode', false)
const states = reactive({})

function itemKey(item) {
  if (!item) return ''
  return String(item.song_id || item.album_id || item.url || `${item.artist || ''}-${item.name || ''}`)
}

API.onMessage((data) => {
  if (data?.type !== 'soulseek_job') return
  const ui = useUi()
  const library = useLibrary()
  const key = itemKey(data.song)
  if (key) {
    states[key] = data.status
  }
  if (data.status === 'done') {
    ui.toast(`SOULSEEK // Pulled FLAC: ${data.song?.name || data.filename || 'Track'}`, {
      kind: 'success',
    })
    library.load({ force: true })
  } else if (data.status === 'error') {
    ui.toast(`SOULSEEK // ${data.message || 'Pull failed'}`, {
      kind: 'error',
    })
  }
})

export function useSoulseek() {
  function getState(item) {
    return states[itemKey(item)] || ''
  }

  async function pullSong(song) {
    const ui = useUi()
    const key = itemKey(song)
    const artist = (song.artists || [])[0] || song.artist || ''
    const title = song.name || song.title || ''
    states[key] = 'downloading'
    try {
      await API.soulseekPull({
        artist,
        title,
        album: song.album_name || song.album || '',
        mode: 'song',
        song_id: song.song_id || '',
        url: song.url || '',
      })
      ui.toast(`SOULSEEK // Searching lossless: ${artist ? `${artist} - ` : ''}${title}`, {
        kind: 'info',
      })
    } catch (err) {
      states[key] = 'error'
      ui.toast(err?.response?.data?.detail || 'Soulseek pull failed', {
        kind: 'error',
      })
    }
  }

  async function pullAlbum(album) {
    const ui = useUi()
    const key = itemKey(album)
    const artist = album.artist || (album.artists || [])[0] || ''
    const title = album.name || album.title || ''
    states[key] = 'downloading'
    try {
      await API.soulseekPull({
        artist,
        album: title,
        mode: 'album',
        song_id: album.album_id || '',
        url: album.url || '',
      })
      ui.toast(`SOULSEEK // Searching album FLAC: ${artist ? `${artist} - ` : ''}${title}`, {
        kind: 'info',
      })
    } catch (err) {
      states[key] = 'error'
      ui.toast(err?.response?.data?.detail || 'Soulseek album pull failed', {
        kind: 'error',
      })
    }
  }

  async function pullQuery(query, mode = 'song') {
    const ui = useUi()
    try {
      await API.soulseekPull({ query, mode })
      ui.toast(`SOULSEEK // Queued ${mode} pull: ${query}`, { kind: 'info' })
    } catch (err) {
      ui.toast(err?.response?.data?.detail || 'Soulseek pull failed', {
        kind: 'error',
      })
    }
  }

  return {
    soulseekMode,
    getState,
    pullSong,
    pullAlbum,
    pullQuery,
  }
}
