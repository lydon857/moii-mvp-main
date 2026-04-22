package main

import (
	"context"
	"flag"
	"fmt"
	"os"
	"os/signal"
	"syscall"
	"time"

	"github.com/8plusclaw/moii/moii-cli/internal/docker"
	"github.com/8plusclaw/moii/moii-cli/internal/reporter"
)

// runWatch 常驻进程：定时检查 ACR + 自动 pull/重启 + 心跳上报。
// 由 install 注册为 systemd / launchd / Windows Scheduled Task，店主不直接调用。
func runWatch(args []string) {
	var (
		root         string
		envName      string
		composeNm    string
		updateEvery  string
		heartbeat    string
		platformURL  string
		storeID      string
	)
	parseFlags("watch", args, func(fs *flag.FlagSet) {
		fs.StringVar(&root, "root", ".", "项目根目录")
		fs.StringVar(&envName, "env", defaultEnvFile, "env 文件名")
		fs.StringVar(&composeNm, "compose", defaultComposeFile, "compose 文件名")
		fs.StringVar(&updateEvery, "interval", "30m", "更新检查间隔（如 30m / 1h）")
		fs.StringVar(&heartbeat, "heartbeat", "5m", "心跳上报间隔")
		fs.StringVar(&platformURL, "platform", "", "平台侧上报 URL（空表示先打本地日志，平台上线后再开）")
		fs.StringVar(&storeID, "store", "", "店铺标识（默认从 hostname 推断）")
	})

	updateInterval, err := time.ParseDuration(updateEvery)
	must(err, "解析 --interval")
	heartbeatInterval, err := time.ParseDuration(heartbeat)
	must(err, "解析 --heartbeat")

	if storeID == "" {
		host, _ := os.Hostname()
		storeID = host
	}

	ctx, cancel := context.WithCancel(context.Background())
	sigCh := make(chan os.Signal, 1)
	signal.Notify(sigCh, syscall.SIGINT, syscall.SIGTERM)
	go func() {
		<-sigCh
		fmt.Fprintln(os.Stderr, "[watch] 收到退出信号，停止...")
		cancel()
	}()

	fmt.Fprintf(os.Stderr, "[watch] 启动 store=%s update=%s heartbeat=%s platform=%q\n",
		storeID, updateInterval, heartbeatInterval, platformURL)

	// 启动时立即跑一次（避免开机后等 30 分钟）
	doUpdate(root, envName, composeNm)
	doHeartbeat(storeID, root, envName, platformURL, "boot")

	updateTick := time.NewTicker(updateInterval)
	defer updateTick.Stop()
	hbTick := time.NewTicker(heartbeatInterval)
	defer hbTick.Stop()

	for {
		select {
		case <-ctx.Done():
			return
		case <-updateTick.C:
			doUpdate(root, envName, composeNm)
		case <-hbTick.C:
			doHeartbeat(storeID, root, envName, platformURL, "")
		}
	}
}

func doUpdate(root, envName, composeNm string) {
	changed, err := updateOnce(updateOptions{
		Root:        root,
		EnvName:     envName,
		ComposeName: composeNm,
		Quiet:       true,
	})
	switch {
	case err != nil:
		fmt.Fprintf(os.Stderr, "[watch] update 失败: %v\n", err)
	case changed:
		fmt.Fprintln(os.Stderr, "[watch] update 完成（有更新已重启）")
	}
}

var lastUpdate time.Time // 简单内存状态，重启清零（接平台后改持久化）

func doHeartbeat(storeID, root, envName, platformURL, notes string) {
	envPath := root + string(os.PathSeparator) + envName
	composePath := root + string(os.PathSeparator) + defaultComposeFile
	states, err := docker.ComposePS(composePath, envPath)
	if err != nil {
		fmt.Fprintf(os.Stderr, "[watch] compose ps 失败: %v\n", err)
		return
	}
	hb := reporter.Heartbeat{
		StoreID:    storeID,
		CLIVersion: Version,
		Notes:      notes,
	}
	for _, s := range states {
		hb.Containers = append(hb.Containers, reporter.ContainerStatus{
			Service: s.Service,
			State:   s.State,
			Status:  s.Status,
		})
	}
	if !lastUpdate.IsZero() {
		hb.LastUpdate = &lastUpdate
	}
	if err := reporter.Send(hb, platformURL); err != nil {
		fmt.Fprintf(os.Stderr, "[watch] heartbeat 失败: %v\n", err)
	}
}
