import { defineConfig } from 'vite';
import vue from '@vitejs/plugin-vue';
import VueI18nPlugin from '@intlify/unplugin-vue-i18n/vite';
import { fileURLToPath, URL } from 'node:url';
export default defineConfig({
    plugins: [
        vue(),
        VueI18nPlugin({
            include: fileURLToPath(new URL('./src/locales/**', import.meta.url)),
            runtimeOnly: false,
            compositionOnly: true,
        }),
    ],
    base: './',
    server: {
        watch: {
            // Playwright 的 trace / 截图产物落在 Vite root 内的 .tmp-playwright（retain-on-failure 时逐帧写入）。
            // 不忽略时 Vite 会把它们当成源码变动、在用例跑到一半时整页 reload，打断正在进行的路由/模块加载
            // （S1.64–S1.66 全量 e2e 两连红都在 flows 引用回跳，见 docs/reports/2026-12-21-admin-a11y-batch.md）。
            ignored: ['**/.tmp-playwright/**', '**/.tmp-*/**', '**/test-results/**'],
        },
    },
    build: {
        outDir: 'dist',
        emptyOutDir: true
    },
    resolve: {
        alias: {
            '@': fileURLToPath(new URL('./src', import.meta.url))
        }
    }
});
