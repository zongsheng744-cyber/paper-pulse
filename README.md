<div align="center">
  <img width="100%" src="https://capsule-render.vercel.app/api?type=waving&color=0:0f172a,50:1d4ed8,100:0ea5e9&height=170&section=header&text=PaperPulse&fontSize=46&fontColor=ffffff&fontAlignY=38&desc=Zero-Server%20Daily%20Research%20Radar%20Powered%20by%20GitHub%20Actions&descAlignY=60&descSize=16&animation=fadeIn" alt="PaperPulse Banner" />

  <p>
    <a href="https://github.com/zongsheng744-cyber/paper-pulse/actions/workflows/daily.yml">
      <img src="https://github.com/zongsheng744-cyber/paper-pulse/actions/workflows/daily.yml/badge.svg" alt="Daily Update Status" />
    </a>
    <a href="https://github.com/zongsheng744-cyber/paper-pulse/stargazers">
      <img src="https://img.shields.io/github/stars/zongsheng744-cyber/paper-pulse?style=flat-square&color=f59e0b" alt="GitHub Stars" />
    </a>
    <a href="https://github.com/zongsheng744-cyber/paper-pulse/network/members">
      <img src="https://img.shields.io/github/forks/zongsheng744-cyber/paper-pulse?style=flat-square&color=38bdf8" alt="GitHub Forks" />
    </a>
    <a href="https://github.com/zongsheng744-cyber/paper-pulse/commits/main">
      <img src="https://img.shields.io/github/last-commit/zongsheng744-cyber/paper-pulse?style=flat-square&color=10b981" alt="Last Commit" />
    </a>
    <a href="LICENSE">
      <img src="https://img.shields.io/badge/License-MIT-6366f1?style=flat-square" alt="MIT License" />
    </a>
  </p>

  <p>
    <a href="https://github.com/zongsheng744-cyber/paper-pulse/generate">
      <img src="https://img.shields.io/badge/%F0%9F%9A%80_Use_This_Template-238636?style=for-the-badge" alt="Use This Template" />
    </a>
    <a href="https://zongsheng744-cyber.github.io/paper-pulse/">
      <img src="https://img.shields.io/badge/%F0%9F%8C%90_Live_Demo-2563eb?style=for-the-badge" alt="Live Demo" />
    </a>
    <a href="https://github.com/zongsheng744-cyber/paper-pulse/stargazers">
      <img src="https://img.shields.io/badge/%E2%AD%90_Star_This_Repo-f59e0b?style=for-the-badge" alt="Star This Repo" />
    </a>
  </p>
</div>

> **Track any research field in 30 seconds.** Define your topics in a single `config.yaml`, and **PaperPulse** automatically fetches the latest preprints every day, updates this README, and publishes a fast, searchable, mobile-friendly web site on GitHub Pages—with **zero servers** and **zero API keys**.

### ✨ Features

| Feature | Description |
| :--- | :--- |
| **Domain-Agnostic** | Works for AI, physics, biology, math, finance, or any field supported by arXiv |
| **Zero-Server & Free** | Runs entirely on GitHub Actions and hosts on GitHub Pages at $0 cost |
| **No API Key Needed** | Fetches live metadata straight from the official arXiv API out of the box |
| **Modern Web UI** | Searchable, filterable static site with dark/light toggle, topic counts & direct PDF links |
| **1-Click Template** | Fork or click **Use this template**, edit `config.yaml`, and you're live |

### ⚙️ How It Works

```mermaid
flowchart LR
    A["config.yaml<br/>(Your Topics)"] --> B["GitHub Actions<br/>(Daily Cron)"]
    B --> C["arXiv API<br/>(Fetch Preprints)"]
    C --> D["README.md<br/>(Daily Digest)"]
    C --> E["GitHub Pages<br/>(Searchable Web UI)"]
