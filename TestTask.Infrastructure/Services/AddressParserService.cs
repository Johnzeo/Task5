
using System.Text.RegularExpressions;

namespace TestTask.Infrastructure.Services;

public class AddressParserService
{
    private static readonly Regex GermanAddressRegex = new(
        @"^\s*(?<street>.+?)\s+(?<houseNo>\d+[a-zA-Z]?(?:\s*[-/]\s*\d+[a-zA-Z]?)?)\s*,?\s+(?<postcode>\d{5})\s+(?<city>.+?)\s*(?:,\s*(?<country>Deutschland|Germany))?\s*$",
        RegexOptions.IgnoreCase | RegexOptions.Compiled);

    public ParsedAddress Parse(string? postalAddress)
    {
        if (string.IsNullOrWhiteSpace(postalAddress))
        {
            return new ParsedAddress();
        }

        var normalizedAddress = Regex.Replace(
            postalAddress.Trim(),
            @"\s+",
            " ");

        var match = GermanAddressRegex.Match(normalizedAddress);

        if (!match.Success)
        {
            return new ParsedAddress();
        }

        return new ParsedAddress
        {
            Street = match.Groups["street"].Value.Trim(),
            HouseNo = match.Groups["houseNo"].Value.Trim(),
            Postcode = match.Groups["postcode"].Value.Trim(),
            City = match.Groups["city"].Value.Trim(),
            Country = match.Groups["country"].Success
                ? match.Groups["country"].Value.Trim()
                : null
        };
    }
}

public class ParsedAddress
{
    public string? Street { get; set; }

    public string? HouseNo { get; set; }

    public string? Postcode { get; set; }

    public string? City { get; set; }

    public string? Country { get; set; }
}
