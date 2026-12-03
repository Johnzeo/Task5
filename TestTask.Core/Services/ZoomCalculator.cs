using TestTask.Core.Entities;

namespace TestTask.Core.Services;

public static class ZoomCalculator
{
    public static ZoomRegion CalculateRegion(
    int videoWidth,
    int videoHeight,
    int mouseX,
    int mouseY,
    double zoomFactor)
    {
        ArgumentOutOfRangeException.ThrowIfNegativeOrZero(videoWidth);
        ArgumentOutOfRangeException.ThrowIfNegativeOrZero(videoHeight);

        if (zoomFactor < 1 || double.IsNaN(zoomFactor) ||
            double.IsInfinity(zoomFactor))
        {
            throw new ArgumentOutOfRangeException(nameof(zoomFactor));
        }

        double width = videoWidth / zoomFactor;
        double height = videoHeight / zoomFactor;

        double x = Math.Clamp(mouseX - width / 2, 0, videoWidth - width);
        double y = Math.Clamp(mouseY - height / 2, 0, videoHeight - height);

        return new ZoomRegion
        {
            X = x,
            Y = y,
            Width = width,
            Height = height,
            ZoomFactor = zoomFactor
        };
    }
    public static double CalculateZoomFactor(
        double elapsedSeconds,
        double startSeconds,
        double rampSeconds,
        double targetZoom)
    {
        if (rampSeconds <= 0)
            throw new ArgumentOutOfRangeException(nameof(rampSeconds));

        if (targetZoom < 1)
            throw new ArgumentOutOfRangeException(nameof(targetZoom));

        double progress = Math.Clamp(
            (elapsedSeconds - startSeconds) / rampSeconds,
            0,
            1);

        
        double easedProgress = progress * progress * (3 - 2 * progress);

        return 1 + (targetZoom - 1) * easedProgress;
    }
}