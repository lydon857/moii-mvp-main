package main

import (
	"flag"
	"fmt"
	"os"
	"path/filepath"

	"github.com/8plusclaw/moii/moii-cli/internal/docker"
	"github.com/8plusclaw/moii/moii-cli/internal/envsync"
)

// updateOptions 同时供 cmd_update 和 cmd_watch 使用。
type updateOptions struct {
	Root        string
	EnvName     string
	ComposeName string
	Tag         string
	CheckOnly   bool
	Quiet       bool // 给 watch 用：少打日志
}

// updateOnce 执行一次完整更新流程，返回 (changed, error)。
// changed=true 表示至少一个镜像有更新且已重启。
func updateOnce(opt updateOptions) (bool, error) {
	rootAbs, err := filepath.Abs(opt.Root)
	if err != nil {
		return false, err
	}
	envPath := filepath.Join(rootAbs, opt.EnvName)
	composePath := filepath.Join(rootAbs, opt.ComposeName)

	if _, err := os.Stat(envPath); err != nil {
		return false, fmt.Errorf("%s 不存在 — 请先 moii-cli install", envPath)
	}

	// [1] env-sync 追加新增变量
	if !opt.Quiet {
		step("[1/3]", "检查 env schema 是否有新增变量...")
	}
	res, err := envsync.Sync(composePath, envPath, envsync.SyncOptions{})
	if err != nil {
		return false, fmt.Errorf("env-sync: %w", err)
	}
	if len(res.Blocking) > 0 {
		warn(fmt.Sprintf("env-sync 追加了新变量但有 %d 项必填留空，编辑后再跑", len(res.Blocking)))
		for _, n := range res.Blocking {
			fmt.Fprintf(os.Stderr, "    - %s\n", n)
		}
		return false, fmt.Errorf("blocking required vars")
	}
	if res.Wrote && !opt.Quiet {
		ok(fmt.Sprintf("追加 %d 个变量", len(res.Additions)))
	} else if !opt.Quiet {
		ok("env schema 无变化")
	}

	// [2] 比对远端镜像 digest
	envFile, err := envsync.ParseEnvFile(envPath)
	if err != nil {
		return false, err
	}
	acrRegistry := envFile["ACR_REGISTRY"]
	if acrRegistry == "" {
		return false, fmt.Errorf("ACR_REGISTRY 未配置")
	}
	useTag := opt.Tag
	if useTag == "" {
		useTag = envFile["IMAGE_TAG"]
	}
	if useTag == "" {
		useTag = defaultImageTag
	}

	if !opt.Quiet {
		step("[2/3]", "检查远端镜像 (tag="+useTag+")...")
	}
	hasUpdate := false
	for _, repo := range []string{"api-server", "langgraph-server"} {
		image := fmt.Sprintf("%s/%s:%s", acrRegistry, repo, useTag)
		local := docker.LocalDigest(image)
		remote, err := docker.RemoteDigest(image)
		if err != nil {
			return false, fmt.Errorf("%s: %w", image, err)
		}
		if local != remote {
			hasUpdate = true
			if !opt.Quiet {
				ok(fmt.Sprintf("%s:%s 有更新", repo, useTag))
			}
		} else if !opt.Quiet {
			ok(fmt.Sprintf("%s:%s 已是最新", repo, useTag))
		}
	}

	if opt.CheckOnly {
		return hasUpdate, nil
	}
	if !hasUpdate {
		if !opt.Quiet {
			ok("所有镜像已是最新，跳过 pull/up")
		}
		return false, nil
	}

	// [3] pull + up
	if !opt.Quiet {
		step("[3/3]", "拉镜像 + 滚动重启...")
	}
	if err := docker.ComposePull(composePath, envPath, docker.Services); err != nil {
		return false, fmt.Errorf("compose pull: %w", err)
	}
	if err := docker.ComposeUp(composePath, envPath, docker.Services); err != nil {
		return false, fmt.Errorf("compose up: %w", err)
	}
	return true, nil
}

func runUpdate(args []string) {
	var (
		root      string
		envName   string
		composeNm string
		tag       string
		checkOnly bool
	)
	parseFlags("update", args, func(fs *flag.FlagSet) {
		fs.StringVar(&root, "root", ".", "项目根目录")
		fs.StringVar(&envName, "env", defaultEnvFile, "env 文件名")
		fs.StringVar(&composeNm, "compose", defaultComposeFile, "compose 文件名")
		fs.StringVar(&tag, "tag", "", "指定 tag（默认读 .env 里 IMAGE_TAG）")
		fs.BoolVar(&checkOnly, "check", false, "只检查不实际拉")
	})

	header("墨一(MOOI) 日常更新", "")
	changed, err := updateOnce(updateOptions{
		Root:        root,
		EnvName:     envName,
		ComposeName: composeNm,
		Tag:         tag,
		CheckOnly:   checkOnly,
	})
	if err != nil {
		errExit(err)
	}
	footer(map[bool]string{true: "更新完成（已重启）", false: "无变化"}[changed], "")
}
