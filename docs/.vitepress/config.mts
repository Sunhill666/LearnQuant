import { defineConfig } from 'vitepress'

const units = [
  { text: '00 准备开发环境', link: '/units/00-getting-started' },
  { text: '01 认识市场与行情', link: '/units/01-market-and-data' },
  { text: '02 获取并检查数据', link: '/units/02-data-quality' },
]

export default defineConfig({
  lang: 'zh-CN',
  title: 'Learn Quant',
  description: '面向程序员的中文量化实战教程',
  head: [
    ['link', { rel: 'icon', type: 'image/x-icon', href: '/favicon.ico' }],
    ['link', { rel: 'icon', type: 'image/png', href: '/favicon.png' }],
    [
      'link',
      {
        rel: 'apple-touch-icon',
        sizes: '180x180',
        href: '/apple-touch-icon.png',
      },
    ],
  ],

  markdown: {
    container: {
      infoLabel: '说明',
      tipLabel: '提示',
      warningLabel: '注意',
      dangerLabel: '警告',
      detailsLabel: '展开查看',
    },
  },

  themeConfig: {
    nav: [
      { text: '首页', link: '/' },
      { text: '学习路线', link: '/guide/' },
      { text: '术语表', link: '/reference/glossary' },
    ],

    sidebar: [
      {
        text: '开始学习',
        items: [{ text: '学习路线', link: '/guide/' }],
      },
      {
        text: '量化实战',
        items: units,
      },
      {
        text: '参考资料',
        items: [
          { text: '量化术语表', link: '/reference/glossary' },
          { text: '教学样例数据', link: '/reference/data/' },
        ],
      },
    ],

    outline: { level: [2, 3], label: '本页内容' },
    editLink: {
      pattern: 'https://github.com/Sunhill666/LearnQuant/edit/main/docs/:path',
      text: '在 GitHub 上编辑此页',
    },
    socialLinks: [
      { icon: 'github', link: 'https://github.com/Sunhill666/LearnQuant' },
    ],
    docFooter: { prev: '上一单元', next: '下一单元' },
    sidebarMenuLabel: '目录',
    returnToTopLabel: '返回顶部',
    darkModeSwitchLabel: '主题',
    externalLinkIcon: true,
    search: { provider: 'local' },
  },
})
