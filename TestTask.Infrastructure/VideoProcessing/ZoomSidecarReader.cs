
using System.Text.Json;
using System.Text.Json.Serialization;
using TestTask.Core.Entities;

namespace TestTask.Infrastructure.VideoProcessing;

public class ZoomSidecarReader
{
    private static readonly JsonSerializerOptions JsonOptions = new()
    {
        PropertyNamingPolicy = JsonNamingPolicy.SnakeCaseLower,
        PropertyNameCaseInsensitive = true,
        Converters = { new JsonStringEnumConverter() }
    };

    public async Task<ZoomRecording> ReadAsync(
        string filePath,
        CancellationToken cancellationToken = default)
    {
        if (!File.Exists(filePath))
        {
            throw new FileNotFoundException(
                "Файл событий приближения не найден.",
                filePath);
        }

        string json = await File.ReadAllTextAsync(
            filePath,
            cancellationToken);

        var recording = JsonSerializer.Deserialize<ZoomRecording>(
            json,
            JsonOptions);

        return recording ?? throw new InvalidOperationException(
            "Не удалось прочитать файл событий приближения.");
    }
}
