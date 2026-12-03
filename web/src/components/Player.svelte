<script lang="ts">
  import { onMount } from 'svelte';
  import { t } from '../lib/i18n';
  import { loadYouTubeApi, type YTPlayer } from '../lib/youtube';

  let { videoId, ontime }: { videoId: string; ontime?: (seconds: number) => void } = $props();

  let host: HTMLDivElement;
  let player: YTPlayer | undefined;
  let pending: number | undefined;
  let failed = $state(false);

  export function seek(seconds: number) {
    if (!player) {
      pending = seconds;
      return;
    }
    player.seekTo(seconds, true);
    player.playVideo();
  }

  onMount(() => {
    let destroyed = false;
    const clock = setInterval(() => {
      const seconds = player?.getCurrentTime();
      if (seconds) ontime?.(seconds);
    }, 500);
    loadYouTubeApi().then(
      (YT) => {
        if (destroyed) return;
        const mount = document.createElement('div');
        host.append(mount);
        const created = new YT.Player(mount, {
          videoId,
          events: {
            onReady() {
              player = created;
              if (pending !== undefined) seek(pending);
              pending = undefined;
            },
          },
        });
      },
      () => (failed = true),
    );
    return () => {
      destroyed = true;
      clearInterval(clock);
      player?.destroy();
    };
  });
</script>

<div class="frame">
  <div bind:this={host} class="host"></div>
  {#if failed}
    <p class="fallback muted">
      {t.player.failed}
      <a href="https://youtu.be/{videoId}">{t.player.openOnYouTube}</a>
    </p>
  {/if}
</div>

<style>
  .frame {
    position: relative;
    aspect-ratio: 16 / 9;
    background: #000;
    border-radius: var(--radius);
    overflow: hidden;
  }

  .host,
  .host :global(iframe) {
    position: absolute;
    inset: 0;
    width: 100%;
    height: 100%;
    border: 0;
  }

  .fallback {
    position: absolute;
    inset: 0;
    display: grid;
    place-content: center;
    text-align: center;
    margin: 0;
  }
</style>
