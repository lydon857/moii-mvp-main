package main

import (
	"flag"
	"fmt"
	"os"
	"path/filepath"

	"github.com/8plusclaw/moii/moii-cli/internal/docker"
	"github.com/8plusclaw/moii/moii-cli/internal/envsync"
	"github.com/8plusclaw/moii/moii-cli/internal/service"
)

func runStatus(args []string) {
	var (
		root    string
		envName string
	)
	parseFlags("status", args, func(fs *flag.FlagSet) {
		fs.StringVar(&root, "root", ".", "项目根目录")
		fs.StringVar(&envName, "env", defaultEnvFile, "env 文件名")
	})

	rootAbs, _ := filepath.Abs(root)
	envPath := filepath.Join(rootAbs, envName)
	composePath := filepath.Join(rootAbs, defaultComposeFile)

	header("墨一(MOOI) 店端状态", "")

	// 系统服务
	step("[1/3]", "常驻服务...")
	if st, err := service.Status(serviceName); err == nil {
		ok(serviceName + ": " + firstLine(st))
	} else {
		warn(serviceName + " 未注册或未运行")
	}

	// 容器状态
	step("[2/3]", "容器状态...")
	if _, err := os.Stat(envPath); err != nil {
		warn(envPath + " 不存在")
	} else {
		states, err := docker.ComposePS(composePath, envPath)
		if err != nil {
			warn("compose ps 失败: " + err.Error())
		} else {
			for _, s := range states {
				marker := "✓"
				if s.State != "running" {
					marker = "✗"
				}
				fmt.Printf("  %s %-30s %-10s %s\n", marker, s.Service, s.State, s.Status)
			}
		}
	}

	// 镜像版本
	step("[3/3]", "镜像版本...")
	envFile, _ := envsync.ParseEnvFile(envPath)
	registry := envFile["ACR_REGISTRY"]
	tag := envFile["IMAGE_TAG"]
	if tag == "" {
		tag = defaultImageTag
	}
	if registry == "" {
		warn("ACR_REGISTRY 未配置")
	} else {
		for _, repo := range []string{"api-server", "langgraph-server"} {
			image := fmt.Sprintf("%s/%s:%s", registry, repo, tag)
			d := docker.LocalDigest(image)
			short := d
			if len(d) > 19 {
				short = d[:19]
			}
			ok(fmt.Sprintf("%s = %s", image, short))
		}
	}
}

func firstLine(s string) string {
	for i, c := range s {
		if c == '\n' {
			return s[:i]
		}
	}
	return s
}
