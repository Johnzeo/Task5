
using TestTask.Core.Entities;

namespace TestTask.Core.Services;

public static class ZoomIntervalBuilder
{
    public static List<ZoomInterval> Build(
        IEnumerable<ZoomEvent> events)
    {
        var intervals = new List<ZoomInterval>();

        ZoomEvent? zoomIn = null;

        foreach (var zoomEvent in events.OrderBy(e => e.TimeSeconds))
        {
            if (zoomEvent.Type == ZoomEventType.In)
            {
                if (zoomIn is null)
                    zoomIn = zoomEvent;
            }
            else if (zoomEvent.Type == ZoomEventType.Out && zoomIn is not null)
            {
                if (zoomEvent.TimeSeconds >= zoomIn.TimeSeconds)
                {
                    intervals.Add(new ZoomInterval
                    {
                        StartSeconds = zoomIn.TimeSeconds,
                        EndSeconds = zoomEvent.TimeSeconds,
                        X = zoomIn.X,
                        Y = zoomIn.Y,
                        HasEnd = true
                    });
                }

                zoomIn = null;
            }
        }

        if (zoomIn is not null)
        {
            intervals.Add(new ZoomInterval
            {
                StartSeconds = zoomIn.TimeSeconds,
                X = zoomIn.X,
                Y = zoomIn.Y,
                HasEnd = false
            });
        }

        return intervals;
    }
}
