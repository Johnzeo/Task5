
using System.Text.Json.Serialization;

namespace TestTask.Core.Entities;

public class ZoomRecording
{
    [JsonPropertyName("width")]
    public int Width { get; set; } = 1280;

    [JsonPropertyName("height")]
    public int Height { get; set; } = 720;

    [JsonPropertyName("fps")]
    public int Fps { get; set; } = 25;

    [JsonPropertyName("zoom_factor")]
    public double ZoomFactor { get; set; } = 2.0;

    [JsonPropertyName("ramp_sec")]
    public double RampSeconds { get; set; } = 0.5;

    [JsonPropertyName("events")]
    public List<ZoomEvent> Events { get; set; } = new();
}
