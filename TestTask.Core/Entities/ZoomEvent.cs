
using System.Text.Json.Serialization;

namespace TestTask.Core.Entities;

public class ZoomEvent
{
    [JsonPropertyName("t")]
    public double TimeSeconds { get; set; }

    [JsonPropertyName("x")]
    public int X { get; set; }

    [JsonPropertyName("y")]
    public int Y { get; set; }

    [JsonPropertyName("type")]
    [JsonConverter(typeof(JsonStringEnumConverter))]
    public ZoomEventType Type { get; set; }
}
