package main

import (
	"flag"
	"fmt"
	"net"
	"net/http"
	"os"
	"path/filepath"
	"time"

	"github.com/8plusclaw/moii/moii-cli/internal/docker"
	"github.com/8plusclaw/moii/moii-cli/internal/envsync"
)

func runDoctor(args []string) {
	var (
		root    string
		envName string
	)
	parseFlags("doctor", args, func(fs *flag.FlagSet) {
		fs.StringVar(&root, "root", ".", "项目根目录")
		fs.StringVar(&envName, "env", defaultEnvFile, "env 文件名")
	})

	header("墨一(MOOI) 诊断", "")
	failures := 0

	// 1. docker
	step("[1/4]", "依赖检查...")
	if err := docker.CheckInstalled(); err != nil {
		failures++
		warn(err.Error())
	} else {
		ok("docker / docker compose v2")
	}

	// 2. env 文件 + 必填项
	step("[2/4]", "env 配置...")
	rootAbs, _ := filepath.Abs(root)
	envPath := filepath.Join(rootAbs, envName)
	if _, err := os.Stat(envPath); err != nil {
		failures++
		warn(envPath + " 不存在 — 请先 moii-cli install")
	} else {
		ef, err := envsync.ParseEnvFile(envPath)
		if err != nil {
			failures++
			warn("解析失败: " + err.Error())
		} else {
			for _, key := range []string{"ACR_REGISTRY", "ACR_USERNAME", "DB_PASSWORD", "REDIS_PASSWORD"} {
				if v, ok := ef[key]; !ok || v == "" {
					failures++
					warn(key + " 未设置")
				} else {
					okStr(key + " 已设置")
				}
			}
		}
	}

	// 3. 端口
	step("[3/4]", "关键端口...")
	for _, port := range []int{8100, 5432, 6379} {
		conn, err := net.DialTimeout("tcp", fmt.Sprintf("127.0.0.1:%d", port), 2*time.Second)
		if err != nil {
			warn(fmt.Sprintf("端口 %d 未监听", port))
		} else {
			conn.Close()
			okStr(fmt.Sprintf("端口 %d 监听中", port))
		}
	}

	// 4. 健康端点
	step("[4/4]", "服务健康...")
	client := &http.Client{Timeout: 3 * time.Second}
	resp, err := client.Get("http://127.0.0.1:8100/health")
	if err != nil || resp.StatusCode != 200 {
		failures++
		warn("langgraph-server /health 不可达")
	} else {
		resp.Body.Close()
		okStr("langgraph-server /health 200")
	}

	footer(map[bool]string{true: "诊断通过", false: fmt.Sprintf("发现 %d 项问题", failures)}[failures == 0], "")
	if failures > 0 {
		os.Exit(1)
	}
}

func okStr(s string) { ok(s) }
