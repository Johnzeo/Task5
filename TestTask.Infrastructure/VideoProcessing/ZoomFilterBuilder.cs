
using System.Globalization;
using TestTask.Core.Entities;

namespace TestTask.Infrastructure.VideoProcessing;

public class ZoomFilterBuilder
{
    public string Build(ZoomRecording recording)
    {
        var intervals = TestTask.Core.Services.ZoomIntervalBuilder
            .Build(recording.Events);

        if (intervals.Count == 0)
            return "null";

        string Number(double value) =>
            value.ToString("0.######", CultureInfo.InvariantCulture);

        string zoomExpression = "1";
        string xExpression = "0";
        string yExpression = "0";

        foreach (var interval in intervals.AsEnumerable().Reverse())
        {
            double start = interval.StartSeconds;
            double ramp = recording.RampSeconds;
            double target = recording.ZoomFactor;

            double end = interval.HasEnd
                ? interval.EndSeconds
                : double.MaxValue;

            string startFrame = Number(start * recording.Fps);
            string rampFrames = Number(ramp * recording.Fps);
            string endFrame = interval.HasEnd
                ? Number(end * recording.Fps)
                : "1e12";

            string progress = $"min(max((on-{startFrame})/{rampFrames},0),1)";
            string smooth = $"({progress})*({progress})*(3-2*({progress}))";

            string zoomIn = $"(1+({Number(target)}-1)*{smooth})";

            string zoomOutProgress =
                $"min(max((on-({endFrame}-{rampFrames}))/{rampFrames},0),1)";

            string zoomOutSmooth =
                $"({zoomOutProgress})*({zoomOutProgress})*(3-2*({zoomOutProgress}))";

            string zoomOut =
                $"({Number(target)}-({Number(target)}-1)*{zoomOutSmooth})";

            string intervalZoom = interval.HasEnd
                ? $"if(gte(on,{endFrame}-{rampFrames}),{zoomOut},{zoomIn})"
                : zoomIn;

            string condition = interval.HasEnd
                ? $"between(on,{startFrame},{endFrame})"
                : $"gte(on,{startFrame})";

            zoomExpression =
                $"if({condition},{intervalZoom},{zoomExpression})";

            string x = Number(interval.X);
            string y = Number(interval.Y);

            xExpression =
                $"if({condition},max(0,min(iw-iw/zoom,{x}-iw/zoom/2)),{xExpression})";

            yExpression =
                $"if({condition},max(0,min(ih-ih/zoom,{y}-ih/zoom/2)),{yExpression})";
        }

        return $"zoompan=z='{zoomExpression}':x='{xExpression}':y='{yExpression}':d=1:s={recording.Width}x{recording.Height}:fps={recording.Fps}";
    }
}
