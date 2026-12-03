
using System.Text.Json;
using TestTask.Core.Entities;
using TestTask.Recorder.Models;
using TestTask.Recorder.Services;
using Microsoft.Playwright;

namespace TestTask.Recorder.Services;

public class BrowserRecorderService
{
    private const int VideoWidth = 1920;
    private const int VideoHeight = 1080;
    private const int VideoFps = 25;

    private readonly WebsiteAutomationService _automationService;

    public BrowserRecorderService()
    {
        _automationService = new WebsiteAutomationService();
    }

    public async Task<string> RecordAsync(
        CompanyData company,
        string outputDirectory)
    {
        Directory.CreateDirectory(outputDirectory);

        using var playwright = await Playwright.CreateAsync();

        var browser = await playwright.Chromium.LaunchAsync(
            new BrowserTypeLaunchOptions
            {
                Headless = false,
                SlowMo = 50
            });

        var zoomEvents = new List<ZoomEvent>();
        var eventsLock = new object();

        try
        {
            var context = await browser.NewContextAsync(
                new BrowserNewContextOptions
                {
                    ViewportSize = new ViewportSize
                    {
                        Width = VideoWidth,
                        Height = VideoHeight
                    },
                    RecordVideoDir = outputDirectory,
                    RecordVideoSize = new RecordVideoSize
                    {
                        Width = VideoWidth,
                        Height = VideoHeight
                    }
                });

            var recordingStart = DateTimeOffset.UtcNow
                .ToUnixTimeMilliseconds();

            var page = await context.NewPageAsync();

            await page.ExposeFunctionAsync(
                "reportZoomEvent",
                (double time, int x, int y, string type) =>
                {
                    lock (eventsLock)
                    {
                        zoomEvents.Add(new ZoomEvent
                        {
                            TimeSeconds = time,
                            X = x,
                            Y = y,
                            Type = type == "in"
                                ? ZoomEventType.In
                                : ZoomEventType.Out
                        });
                    }

                    return Task.CompletedTask;
                });

            var zoomScript = $$"""
                (() => {
                    let mouseX = 960;
                    let mouseY = 540;

                    const recordingStart = {{recordingStart}};

                    // Безопасно читаем сохранённое состояние.
                    function readZoomState() {
                        try {
                            return sessionStorage.getItem(
                                '__recorder_zoom_active'
                            ) === 'true';
                        } catch {
                            return false;
                        }
                    }

                    function saveZoomState(value) {
                        try {
                            sessionStorage.setItem(
                                '__recorder_zoom_active',
                                value ? 'true' : 'false'
                            );
                        } catch {
                            // Хранилище может быть недоступно.
                        }
                    }

                    let zoomActive = readZoomState();

                    // Координаты поступают только от MouseHelper.
                    window.__setRecorderCursor = (x, y) => {
                        mouseX = Math.round(x);
                        mouseY = Math.round(y);
                    };

                    function showIndicator(x, y, type) {
                        let ring = document.getElementById('__zoom_indicator');

                        if (!ring) {
                            ring = document.createElement('div');
                            ring.id = '__zoom_indicator';

                            Object.assign(ring.style, {
                                position: 'fixed',
                                width: '44px',
                                height: '44px',
                                border: '3px solid',
                                borderRadius: '50%',
                                pointerEvents: 'none',
                                zIndex: '2147483647',
                                transform: 'translate(-50%, -50%)',
                                boxSizing: 'border-box'
                            });

                            document.documentElement.appendChild(ring);
                        }

                        ring.style.left = (x + 2) + 'px';
                        ring.style.top = (y + 1) + 'px';

                        ring.style.borderColor =
                            type === 'in' ? '#00ff66' : '#ff4444';

                        ring.style.display = 'block';

                        clearTimeout(ring.hideTimer);

                        ring.hideTimer = setTimeout(() => {
                            ring.style.display = 'none';
                        }, 700);
                    }

                    function toggleZoom(x, y) {
                        zoomActive = !zoomActive;

                        saveZoomState(zoomActive);

                        const type = zoomActive ? 'in' : 'out';

                        const time =
                            (Date.now() - recordingStart) / 1000;

                        window.reportZoomEvent(
                            time,
                            Math.round(x),
                            Math.round(y),
                            type
                        );

                        showIndicator(x, y, type);
                    }

                    document.addEventListener('keydown', event => {
                        if (event.key !== 'F5') {
                            return;
                        }

                        event.preventDefault();
                        event.stopImmediatePropagation();

                        if (event.repeat) {
                            return;
                        }

                        toggleZoom(mouseX, mouseY);
                    }, true);

                    window.__zoomAt = (x, y) => {
                        window.__setRecorderCursor(x, y);
                        toggleZoom(x, y);
                    };
                })();
                """;

            
            await page.AddInitScriptAsync(zoomScript);

            try
            {
                await _automationService.ExecuteAsync(page, company);

                var video = page.Video;

                await context.CloseAsync();

                var videoPath = await video!.PathAsync();

                List<ZoomEvent> events;

                lock (eventsLock)
                {
                    events = zoomEvents
                        .OrderBy(e => e.TimeSeconds)
                        .ToList();
                }

                if (events.Count > 0)
                {
                    var recording = new
                    {
                        width = VideoWidth,
                        height = VideoHeight,
                        fps = VideoFps,
                        zoom_factor = 2.0,
                        ramp_sec = 0.5,
                        events = events.Select(e => new
                        {
                            t = e.TimeSeconds,
                            x = e.X,
                            y = e.Y,
                            type = e.Type == ZoomEventType.In
                                ? "in"
                                : "out"
                        })
                    };

                    string json = JsonSerializer.Serialize(
                        recording,
                        new JsonSerializerOptions
                        {
                            WriteIndented = true
                        });

                    await File.WriteAllTextAsync(
                        videoPath + ".zoom.json",
                        json);
                }

                return videoPath;
            }
            finally
            {
                await context.CloseAsync();
            }
        }
        finally
        {
            await browser.CloseAsync();
        }
    }
}
